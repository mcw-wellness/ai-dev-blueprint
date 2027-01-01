import json
import tempfile
import unittest
from pathlib import Path

import spot_test as st


class FakeCloud:
    """A cloud, an ssh and an rsync that live in memory. Time moves only when someone sleeps or a command runs."""

    def __init__(self, tmp):
        self.tmp = Path(tmp)
        self.t = 1_800_000_000.0
        self.instances = {}
        self.groups = {"spot-test"}
        self.images = []
        self.snapshots = set()
        self.no_capacity = {}          # instance type -> error code
        self.ssh_answers = True
        self.command_exit = 0
        self.command_seconds = 300
        self.copy_exit = 0
        self.fetch_exit = 0
        self.state_reason = None       # set: the machine is gone when the command returns
        self.report_running_for = 0    # describe calls that still say „running“ after the machine went away
        self.price_fails = False
        self.terminate_fails = 0
        self.command_raises = None
        self.copy_loses_machine = None
        self.commands = []
        self.copied_files = None
        self.fetched = []
        self.user_data = None
        self.launch = None

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s

    @staticmethod
    def _opt(argv, flag):
        return argv[argv.index(flag) + 1] if flag in argv else None

    def __call__(self, argv, input=None, capture=True):
        tool = argv[0]
        if tool == "aws":
            return self._aws(argv[2], argv)
        if tool == "ssh-keygen":
            Path(self._opt(argv, "-f") + ".pub").write_text("ssh-ed25519 AAAAfake run-key\n")
            return 0, "", ""
        if tool == "git":
            return 0, "a.txt\0gone.txt\0sub/b.txt\0", ""
        if tool == "ssh":
            return self._ssh(argv[-1])
        if tool == "rsync":
            if argv[-1].startswith("runner@"):          # to the machine
                if "--files-from=-" in argv:
                    self.copied_files = input
                if self.copy_loses_machine:
                    for i in self.instances.values():
                        i.update(state="terminated", reason=self.copy_loses_machine)
                    return 255, "", "connection closed"
                return self.copy_exit, "", "copy broke" if self.copy_exit else ""
            self.fetched.append(argv[-2])
            return self.fetch_exit, "", "no such file" if self.fetch_exit else ""
        raise AssertionError(f"unexpected command {argv}")

    def _ssh(self, remote):
        if remote == "true":
            return (0, "", "") if self.ssh_answers else (255, "", "refused")
        if "spot-test-files" in remote or remote == "sync":
            return 0, "", ""
        self.commands.append(remote)
        self.t += self.command_seconds
        if self.command_raises:
            raise self.command_raises
        if self.state_reason:
            for i in self.instances.values():
                i.update(state="terminated", reason=self.state_reason)
            return 255, "", ""
        return self.command_exit, "", ""

    def _aws(self, op, argv):
        j = lambda o: (0, json.dumps(o), "")
        if op == "describe-subnets":
            return j({"Subnets": [{"VpcId": "vpc-1", "AvailabilityZone": "zone-a"}]})
        if op == "describe-security-groups":
            self.group_asked = next(f for f in argv if f.startswith("Name=group-name,Values=")).split("=")[-1]
            return j({"SecurityGroups": [{"GroupId": f"sg-of-{self.group_asked}"}] if self.group_asked in self.groups else []})
        if op == "describe-images":
            wanted = [f for f in argv if f.startswith("Name=tag:spot-test-image")]
            if wanted:
                name = wanted[0].split("Values=")[1]
                return j({"Images": [i for i in self.images if i["name"] == name and i["State"] == "available"]})
            ids = self._opt(argv, "--image-ids")
            if ids:
                return j({"Images": [i for i in self.images if i["ImageId"] == ids]})
            self.plain_pattern = next(f for f in argv if f.startswith("Name=name,Values="))
            return j({"Images": [{"ImageId": "ami-plain", "RootDeviceName": "/dev/sda1", "CreationDate": "2026"}]})
        if op == "run-instances":
            kind = self._opt(argv, "--instance-type")
            if kind in self.no_capacity:
                code = self.no_capacity[kind]
                return 254, "", f"An error occurred ({code}) when calling the RunInstances operation: no"
            iid = f"i-{len(self.instances) + 1}"
            self.instances[iid] = {"state": "running", "type": kind, "reason": None}
            self.user_data = Path(self._opt(argv, "--user-data").replace("file://", "")).read_text()
            self.launch = argv
            return j({"Instances": [{"InstanceId": iid, "PrivateIpAddress": "10.0.0.9"}]})
        if op == "describe-spot-price-history":
            if self.price_fails:
                return 254, "", "An error occurred (RequestLimitExceeded) when calling DescribeSpotPriceHistory: slow down"
            return j({"SpotPriceHistory": [{"SpotPrice": "0.240000"}]})
        if op == "describe-instances":
            ids = self._opt(argv, "--instance-ids")
            if ids:
                i = self.instances[ids]
                if i["state"] != "running" and self.report_running_for > 0:
                    self.report_running_for -= 1
                    return j({"Reservations": [{"Instances": [{"State": {"Name": "running"}}]}]})
                return j({"Reservations": [{"Instances": [
                    {"State": {"Name": i["state"]}, "StateReason": {"Code": i["reason"] or ""}}]}]})
            return j({"Reservations": [{"Instances": [
                {"InstanceId": k, "InstanceType": v["type"], "LaunchTime": "2027-01-15T08:00:00+00:00"}
                for k, v in self.instances.items() if v["state"] == "running"]}]})
        if op == "terminate-instances":
            if self.terminate_fails > 0:
                self.terminate_fails -= 1
                return 254, "", "An error occurred (ExpiredToken) when calling TerminateInstances: expired"
            self.instances[self._opt(argv, "--instance-ids")]["state"] = "terminated"
            return j({})
        if op == "get-console-output":
            return j({"Output": "boot log"})
        if op == "create-image":
            n = len(self.images) + 1
            tags = self._opt(argv, "--tag-specifications")
            name = tags.split("Key=spot-test-image,Value=")[1].split("}")[0]
            self.images.append({"ImageId": f"ami-{n}", "name": name, "State": "available",
                                "CreationDate": f"2027-01-{n:02d}", "RootDeviceName": "/dev/sda1",
                                "BlockDeviceMappings": [{"Ebs": {"SnapshotId": f"snap-{n}"}}]})
            self.snapshots.add(f"snap-{n}")
            return j({"ImageId": f"ami-{n}"})
        if op == "deregister-image":
            self.images = [i for i in self.images if i["ImageId"] != self._opt(argv, "--image-id")]
            return j({})
        if op == "delete-snapshot":
            self.snapshots.discard(self._opt(argv, "--snapshot-id"))
            return j({})
        raise AssertionError(f"unexpected aws call {argv}")

    def alive(self):
        return [k for k, v in self.instances.items() if v["state"] == "running"]


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.work = root / "work"
        (self.work / "sub").mkdir(parents=True)
        (self.work / "a.txt").write_text("a")
        (self.work / "sub" / "b.txt").write_text("b")
        self.cloud = FakeCloud(root)
        self.said = []
        self.env = st.Env(sh=self.cloud, now=self.cloud.now, sleep=self.cloud.sleep, home=root / "home",
                          subnet="subnet-1", say=self.said.append)

    def log(self):
        return [json.loads(line) for line in (Path(self.tmp.name) / "home" / "runs.jsonl").read_text().splitlines()]


class Run(Case):
    def test_run_ends_with_the_commands_exit_code_and_no_machine_left(self):
        self.cloud.command_exit = 0

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, 0)
        self.assertEqual(self.cloud.alive(), [])
        self.assertIn("npm test", self.cloud.commands[0])

    def test_a_failing_command_passes_its_exit_code_through_and_the_machine_is_terminated(self):
        self.cloud.command_exit = 3

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, 3)
        self.assertEqual(self.cloud.alive(), [])

    def test_the_machine_is_terminated_when_the_copy_fails(self):
        self.cloud.copy_exit = 12

        with self.assertRaises(st.Failure):
            st.run(self.env, self.work, "npm test")

        self.assertEqual(self.cloud.alive(), [])
        self.assertEqual(self.cloud.commands, [])
        self.assertEqual([e["event"] for e in self.log()], ["start", "end"])

    def test_the_machine_is_terminated_when_ssh_never_answers(self):
        self.cloud.ssh_answers = False

        with self.assertRaises(st.Failure) as raised:
            st.run(self.env, self.work, "npm test")

        self.assertIn("ssh", str(raised.exception))
        self.assertEqual(self.cloud.alive(), [])

    def test_the_start_script_carries_the_runs_key_and_the_shutdown_after_max_min(self):
        st.run(self.env, self.work, "npm test", max_min=45)

        self.assertIn("ssh-ed25519 AAAAfake run-key", self.cloud.user_data)
        self.assertIn("--on-active=45m", self.cloud.user_data)
        self.assertIn("poweroff", self.cloud.user_data)

    def test_the_machine_is_asked_for_at_spot_price_and_terminates_on_shutdown(self):
        st.run(self.env, self.work, "npm test")

        self.assertIn("MarketType=spot", " ".join(self.cloud.launch))
        self.assertEqual(self.cloud._opt(self.cloud.launch, "--instance-initiated-shutdown-behavior"), "terminate")

    def test_without_a_name_and_a_group_the_machine_is_named_after_the_work_folder_and_is_in_the_group_spot_test(self):
        st.run(self.env, self.work, "npm test")

        tags = " ".join(self.cloud.launch)
        self.assertIn("{Key=spot-test,Value=1}", tags)
        self.assertIn("{Key=Name,Value=spot-test-work}", tags)
        self.assertEqual(self.cloud._opt(self.cloud.launch, "--security-group-ids"), "sg-of-spot-test")

    def test_a_machine_can_be_given_a_name_of_its_own_and_keeps_the_tag_it_is_found_by(self):
        st.main(["run", "--dir", str(self.work), "--name", "load-db", "--", "npm test"], env=self.env)

        tags = " ".join(self.cloud.launch)
        self.assertIn("{Key=Name,Value=load-db}", tags)
        self.assertIn("{Key=spot-test,Value=1}", tags)

    def test_a_machine_can_be_put_into_another_security_group(self):
        self.cloud.groups.add("load")

        st.main(["run", "--dir", str(self.work), "--group", "load", "--", "npm test"], env=self.env)

        self.assertEqual(self.cloud._opt(self.cloud.launch, "--security-group-ids"), "sg-of-load")

    def test_a_security_group_that_is_not_there_starts_no_machine_and_is_named(self):
        code = st.main(["run", "--dir", str(self.work), "--group", "load", "--", "npm test"], env=self.env)

        self.assertEqual(code, st.EXIT_FAILURE)
        self.assertEqual(self.cloud.instances, {})
        self.assertIn("no security group 'load'", " ".join(self.said))

    def test_nested_virtualisation_can_still_be_shortened_as_before_there_were_names(self):
        st.main(["run", "--dir", str(self.work), "--n", "--", "npm test"], env=self.env)

        self.assertIn("NestedVirtualization=enabled", " ".join(self.cloud.launch))

    def test_a_name_that_would_break_the_tags_is_refused(self):
        with self.assertRaises(SystemExit):
            st.main(["run", "--dir", str(self.work), "--name", "a,b}", "--", "npm test"], env=self.env)

    def test_files_deleted_in_the_work_folder_are_not_copied(self):
        st.run(self.env, self.work, "npm test")

        self.assertEqual(self.cloud.copied_files, "a.txt\0sub/b.txt\0")

    def test_the_second_type_is_used_when_the_first_has_no_spot_capacity(self):
        self.cloud.no_capacity = {"big-1": "InsufficientInstanceCapacity"}

        code = st.run(self.env, self.work, "npm test", types=["big-1", "big-2"])

        self.assertEqual(code, 0)
        self.assertEqual(self.log()[0]["type"], "big-2")

    def test_without_a_type_generation_8_is_asked_for_first_and_generation_7_next(self):
        self.cloud.no_capacity = {"c8g.4xlarge": "InsufficientInstanceCapacity"}

        st.run(self.env, self.work, "npm test")

        self.assertEqual(self.log()[0]["type"], "c7g.4xlarge")

    def test_the_plain_image_fits_the_processor_of_the_machine_type(self):
        for kind, arch in (("c8g.xlarge", "arm64"), ("c7gd.xlarge", "arm64"), ("m8i.xlarge", "amd64"),
                           ("c7a.2xlarge", "amd64"), ("g5.xlarge", "amd64")):
            st.run(self.env, self.work, "npm test", types=[kind])
            self.assertIn(f"-{arch}-server-", self.cloud.plain_pattern, kind)

    def test_types_of_both_processor_kinds_in_one_list_are_refused_before_anything_is_started(self):
        with self.assertRaises(st.Failure):
            st.run(self.env, self.work, "npm test", types=["c8g.xlarge", "c8i.xlarge"])

        self.assertEqual(self.cloud.instances, {})

    def test_nested_virtualisation_is_switched_on_only_when_asked_for(self):
        st.run(self.env, self.work, "npm test", types=["m8i.xlarge"])
        self.assertNotIn("--cpu-options", self.cloud.launch)

        code = st.main(["run", "--nested-virtualization", "--type", "m8i.xlarge", "--dir", str(self.work), "--", "x"], self.env)

        self.assertEqual(code, 0)
        self.assertEqual(self.cloud._opt(self.cloud.launch, "--cpu-options"), "NestedVirtualization=enabled")

    def test_bake_can_switch_nested_virtualisation_on_too(self):
        st.main(["bake", "emu", "--nested-virtualization", "--type", "m8i.xlarge", "--dir", str(self.work), "--", "x"], self.env)

        self.assertEqual(self.cloud._opt(self.cloud.launch, "--cpu-options"), "NestedVirtualization=enabled")

    def test_no_capacity_in_any_type_ends_with_70_and_nothing_running(self):
        self.cloud.no_capacity = {"big-1": "InsufficientInstanceCapacity", "big-2": "SpotMaxPriceTooLow"}

        code = st.run(self.env, self.work, "npm test", types=["big-1", "big-2"])

        self.assertEqual(code, st.EXIT_NO_CAPACITY)
        self.assertEqual(self.cloud.instances, {})

    def test_a_quota_error_is_not_retried_with_another_type(self):
        self.cloud.no_capacity = {"big-1": "MaxSpotInstanceCountExceeded"}

        with self.assertRaises(st.AwsError):
            st.run(self.env, self.work, "npm test", types=["big-1", "big-2"])

        self.assertEqual(self.cloud.instances, {})

    def test_a_machine_taken_back_by_the_cloud_is_reported_as_75(self):
        self.cloud.state_reason = "Server.SpotInstanceTermination"

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, st.EXIT_TAKEN_BACK)
        self.assertIn("took the machine back", " ".join(self.said))

    def test_a_machine_that_hit_its_time_limit_is_reported_as_76(self):
        self.cloud.state_reason = "Client.InstanceInitiatedShutdown"

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, st.EXIT_TIME_LIMIT)

    def test_a_machine_the_cloud_still_calls_running_for_a_moment_is_still_reported_as_taken_back(self):
        self.cloud.state_reason = "Server.SpotInstanceTermination"
        self.cloud.report_running_for = 3

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, st.EXIT_TAKEN_BACK)
        self.assertEqual(self.log()[-1]["exit"], st.EXIT_TAKEN_BACK)

    def test_a_machine_taken_back_during_the_copy_is_reported_as_75(self):
        self.cloud.copy_loses_machine = "Server.SpotInstanceTermination"

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, st.EXIT_TAKEN_BACK)

    def test_nothing_is_fetched_from_a_machine_that_is_gone(self):
        self.cloud.state_reason = "Server.SpotInstanceTermination"

        st.run(self.env, self.work, "npm run e2e", fetch=["e2e/report"])

        self.assertEqual(self.cloud.fetched, [])

    def test_a_command_that_itself_ends_with_75_still_gets_its_files_fetched(self):
        self.cloud.command_exit = 75

        code = st.run(self.env, self.work, "npm run e2e", fetch=["e2e/report"])

        self.assertEqual(code, 75)
        self.assertEqual(len(self.cloud.fetched), 1)

    def test_a_kill_signal_during_the_command_terminates_the_machine_and_writes_the_end_line(self):
        self.cloud.command_raises = SystemExit(143)

        with self.assertRaises(SystemExit):
            st.run(self.env, self.work, "npm test")

        self.assertEqual(self.cloud.alive(), [])
        self.assertEqual([e["event"] for e in self.log()], ["start", "end"])

    def test_a_failed_price_lookup_starts_no_machine(self):
        self.cloud.price_fails = True

        with self.assertRaises(st.AwsError):
            st.run(self.env, self.work, "npm test")

        self.assertEqual(self.cloud.instances, {})

    def test_a_terminate_call_that_fails_once_is_tried_again(self):
        self.cloud.terminate_fails = 1

        code = st.run(self.env, self.work, "npm test")

        self.assertEqual(code, 0)
        self.assertEqual(self.cloud.alive(), [])

    def test_a_machine_that_cannot_be_terminated_is_named_as_still_running_and_stays_open_in_the_log(self):
        self.cloud.terminate_fails = 3

        with self.assertRaises(st.Failure) as raised:
            st.run(self.env, self.work, "npm test")

        self.assertIn("i-1 is STILL RUNNING", str(raised.exception))
        self.assertEqual([e["event"] for e in self.log()], ["start"])

    def test_a_failed_fetch_after_a_failed_command_keeps_the_commands_exit_code_and_names_the_path(self):
        self.cloud.command_exit = 1
        self.cloud.fetch_exit = 23

        code = st.run(self.env, self.work, "npm run e2e", fetch=["e2e/report"])

        self.assertEqual(code, 1)
        self.assertIn("could not fetch e2e/report", " ".join(self.said))

    def test_fetch_copies_back_also_after_a_failed_command(self):
        self.cloud.command_exit = 1

        code = st.run(self.env, self.work, "npm run e2e", fetch=["e2e/report"])

        self.assertEqual(code, 1)
        self.assertEqual(self.cloud.fetched, ["runner@10.0.0.9:work/./e2e/report"])

    def test_a_failed_fetch_after_a_passed_command_fails_the_run(self):
        self.cloud.fetch_exit = 23

        code = st.run(self.env, self.work, "npm run e2e", fetch=["e2e/report"])

        self.assertEqual(code, st.EXIT_FETCH_FAILED)
        self.assertEqual(self.cloud.alive(), [])

    def test_an_unknown_image_name_fails_before_anything_is_started(self):
        with self.assertRaises(st.Failure):
            st.run(self.env, self.work, "npm test", image="nope")

        self.assertEqual(self.cloud.instances, {})

    def test_the_newest_image_of_a_name_is_used(self):
        self.cloud.images = [
            {"ImageId": "ami-old", "name": "pms", "State": "available", "CreationDate": "2027-01-01", "RootDeviceName": "/dev/sda1"},
            {"ImageId": "ami-new", "name": "pms", "State": "available", "CreationDate": "2027-01-02", "RootDeviceName": "/dev/sda1"},
        ]

        st.run(self.env, self.work, "npm test", image="pms")

        self.assertEqual(self.cloud._opt(self.cloud.launch, "--image-id"), "ami-new")


class Cost(Case):
    def test_a_run_is_in_the_log_with_its_seconds_and_price(self):
        self.cloud.command_seconds = 600

        st.run(self.env, self.work, "npm test")

        start, end = self.log()
        self.assertEqual((start["event"], start["price"], start["type"]), ("start", 0.24, "c8g.4xlarge"))
        self.assertEqual((end["event"], end["id"], end["exit"]), ("end", start["id"], 0))
        self.assertGreaterEqual(end["seconds"], 600)

    def test_cost_is_seconds_at_the_spot_price_summed_per_day(self):
        self.cloud.command_seconds = 1800
        st.run(self.env, self.work, "npm test")
        st.run(self.env, self.work, "npm test")

        days = st.cost(self.env)

        (day, total), = days.items()
        self.assertEqual(total["runs"], 2)
        self.assertAlmostEqual(total["usd"], 0.24, places=2)

    def test_a_run_shorter_than_a_minute_costs_a_minute(self):
        self.cloud.command_seconds = 1

        st.run(self.env, self.work, "true")

        (total,) = st.cost(self.env).values()
        self.assertAlmostEqual(total["usd"], 0.24 / 60, places=4)

    def test_a_start_without_an_end_counts_up_to_its_time_limit(self):
        st.log_event(self.env, {"event": "start", "id": "i-dead", "type": "c7g.4xlarge", "price": 0.24,
                                "t": self.cloud.now(), "max_min": 60})
        self.cloud.sleep(5 * 3600)

        (total,) = st.cost(self.env).values()

        self.assertAlmostEqual(total["usd"], 0.24, places=3)

    def ran(self, name, folder, seconds):
        """One run at 1 USD an hour from this folder."""
        st.log_event(self.env, {"event": "start", "id": name, "type": "x", "price": 1.0, "t": self.cloud.now(),
                                "max_min": 600, "dir": folder})
        st.log_event(self.env, {"event": "end", "id": name, "t": self.cloud.now(), "seconds": seconds, "exit": 0})

    def test_cost_is_also_summed_per_ticket_read_from_the_work_folder(self):
        self.ran("i-1", "/home/x/shop.worktrees/SHOP-12/apps/web", 3600)
        self.ran("i-2", "/home/x/shop.worktrees/SHOP-12", 1800)
        self.ran("i-3", "/home/x/shop.worktrees/SHOP-7", 3600)
        self.ran("i-4", "/tmp/try-1", 3600)

        tickets = st.cost(self.env, by=st.ticket_of)

        self.assertEqual({k: (v["runs"], v["usd"]) for k, v in tickets.items()},
                         {"SHOP-12": (2, 1.5), "SHOP-7": (1, 1.0), "no ticket": (1, 1.0)})

    def test_a_run_in_a_tickets_work_folder_counts_for_that_ticket(self):
        folder = Path(self.tmp.name) / "SHOP-12" / "web"
        folder.mkdir(parents=True)

        st.run(self.env, folder, "npm test")

        self.assertEqual(list(st.cost(self.env, by=st.ticket_of)), ["SHOP-12"])

    def test_the_report_shows_the_days_and_the_tickets(self):
        self.ran("i-1", "/home/x/shop.worktrees/SHOP-12", 4 * 3600)

        days, tickets = st.cost_report(self.env).split("\n\n")

        self.assertRegex(days.splitlines()[1], r"^\d{4}-\d\d-\d\d +1 +240\.0 +4\.00$")
        self.assertRegex(tickets.splitlines()[1], r"^SHOP-12 +1 +240\.0 +4\.00$")

    def test_a_broken_line_in_the_log_is_named(self):
        st.log_event(self.env, {"event": "start", "id": "i-1", "type": "x", "price": 1.0, "t": self.cloud.now(), "max_min": 60})
        with open(Path(self.tmp.name) / "home" / "runs.jsonl", "a") as f:
            f.write('{"event": "en')

        with self.assertRaises(st.Failure) as raised:
            st.cost(self.env)

        self.assertIn("line 2", str(raised.exception))


class Bake(Case):
    def test_bake_makes_an_image_of_that_name_and_terminates_the_machine(self):
        code = st.bake(self.env, self.work, "pms", "npm ci")

        self.assertEqual(code, 0)
        self.assertEqual([i["name"] for i in self.cloud.images], ["pms"])
        self.assertEqual(self.cloud.alive(), [])

    def test_bake_deletes_the_older_image_of_that_name_with_its_disk_copy(self):
        st.bake(self.env, self.work, "pms", "npm ci")

        st.bake(self.env, self.work, "pms", "npm ci")

        self.assertEqual([i["ImageId"] for i in self.cloud.images], ["ami-2"])
        self.assertEqual(self.cloud.snapshots, {"snap-2"})

    def test_bake_leaves_images_of_other_names_alone(self):
        st.bake(self.env, self.work, "web", "npm ci")

        st.bake(self.env, self.work, "pms", "npm ci")

        self.assertEqual(sorted(i["name"] for i in self.cloud.images), ["pms", "web"])

    def test_bake_does_not_delete_an_image_that_a_bake_beside_it_made_later(self):
        st.bake(self.env, self.work, "pms", "npm ci")
        self.cloud.images.append({"ImageId": "ami-later", "name": "pms", "State": "available",
                                  "CreationDate": "2027-01-09", "RootDeviceName": "/dev/sda1"})

        st.bake(self.env, self.work, "pms", "npm ci")

        self.assertEqual(sorted(i["ImageId"] for i in self.cloud.images), ["ami-3", "ami-later"])

    def test_a_failed_setup_command_makes_no_image(self):
        self.cloud.command_exit = 2

        code = st.bake(self.env, self.work, "pms", "npm ci")

        self.assertEqual(code, 2)
        self.assertEqual(self.cloud.images, [])
        self.assertEqual(self.cloud.alive(), [])


class CommandLine(Case):
    def test_options_and_the_command_are_told_apart_at_the_double_dash(self):
        code = st.main(["bake", "web", "--from", "pms", "--", "npm ci && npm run build"], env=self.env)

        self.assertEqual(code, st.EXIT_FAILURE)  # no image „pms“ to start from: --from was read as an option
        self.assertIn("no image called 'pms'", " ".join(self.said))

    def test_the_command_reaches_the_machine_as_written(self):
        st.main(["run", "--", "npm ci && npm test"], env=self.env)

        self.assertIn("npm ci && npm test", self.cloud.commands[0])

    def test_a_run_that_could_not_be_carried_out_ends_with_71_not_with_a_test_failure(self):
        self.cloud.copy_exit = 12

        code = st.main(["run", "--", "npm test"], env=self.env)

        self.assertEqual(code, st.EXIT_FAILURE)

    def test_a_time_limit_of_zero_minutes_is_refused(self):
        with self.assertRaises(SystemExit):
            st.main(["run", "--max-min", "0", "--", "npm test"], env=self.env)

        self.assertEqual(self.cloud.instances, {})


class Listing(Case):
    def test_list_shows_the_machines_that_are_alive(self):
        self.cloud.instances["i-7"] = {"state": "running", "type": "c7g.4xlarge", "reason": None}

        text = st.list_report(self.env)

        self.assertIn("i-7", text)
        self.assertIn("c7g.4xlarge", text)


if __name__ == "__main__":
    unittest.main()
