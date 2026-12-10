"""Cover the Docker image identity and isolation checks shared by the demo tools."""

import json
import unittest
from unittest.mock import patch

from load_demo import ROOT, TASK_LABEL, inspect


MANIFEST_ID = "sha256:6ff41ba17da63807b29f680dda4e1141ec0862ccd3ba14bde7c702115693906a"
CONFIG_ID = "sha256:d4ba5100b16d85152016002f388ebff4db9d40d9b2755b34f8ee8a7f964ca101"
IMAGE = "containers.intersystems.com/intersystems/supplychainorchestrator-community@" + MANIFEST_ID
CONTAINER = "holiday-rush-demo"


class DemoContainerTests(unittest.TestCase):
    def check_target(self, reported_id, expected_id, *, labels=None, mounts=()):
        instance = {
            "Image": reported_id,
            "Config": {"Labels": {"org.codex.task": TASK_LABEL} if labels is None else labels},
            "HostConfig": {"NetworkMode": "none", "PortBindings": {}},
            "Mounts": list(mounts),
        }
        return [
            json.dumps([instance]),
            json.dumps({"services": {"sco": {"image": IMAGE}}}),
            json.dumps([{"Id": reported_id}, {"Id": expected_id}]),
        ]

    def test_container_matches_the_pin_on_manifest_and_config_id_engines(self):
        for image_id in (MANIFEST_ID, CONFIG_ID):
            with self.subTest(image_id=image_id):
                with patch("load_demo.docker", side_effect=self.check_target(image_id, image_id)) as docker:
                    inspect(CONTAINER)
                    docker.assert_any_call("compose", "--file", ROOT / "compose.yaml", "config", "--format", "json")
                    docker.assert_called_with("image", "inspect", image_id, IMAGE)

    def test_isolated_label_does_not_allow_the_wrong_image(self):
        with patch("load_demo.docker", side_effect=self.check_target("sha256:unrelated", CONFIG_ID)):
            with self.assertRaisesRegex(ValueError, "matches the SCO image pinned"):
                inspect(CONTAINER)

    def test_mounted_or_unlabeled_container_is_rejected_before_image_lookup(self):
        invalid = (
            ({"org.codex.task": "different-task"}, ()),
            (None, ({"Type": "bind"},)),
        )
        for labels, mounts in invalid:
            with self.subTest(labels=labels, mounts=mounts):
                with patch("load_demo.docker", side_effect=self.check_target(CONFIG_ID, CONFIG_ID, labels=labels, mounts=mounts)) as docker:
                    with self.assertRaises(ValueError):
                        inspect(CONTAINER)
                    docker.assert_called_once_with("container", "inspect", CONTAINER)


if __name__ == "__main__":
    unittest.main()
