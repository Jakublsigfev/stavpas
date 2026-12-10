import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nastroje"))
import priprav_ai  # noqa: E402


def test_find_asset_skips_releases_without_binaries():
    releases = [
        {"tag_name": "v1.1.1", "assets": [{"name": "nightly-tag.txt"}]},
        {"tag_name": "b13146", "assets": [{"name": "llama-b13146-xcframework.zip"}]},
        {"tag_name": "b13145", "assets": [{"name": "llama-b13145-bin-win-cpu-x64.zip"},
                                          {"name": "llama-b13145-bin-macos-arm64.tar.gz"}]},
    ]
    tag, asset = priprav_ai.find_asset(releases, [r"bin-win-cpu-x64\.zip$"])
    assert tag == "b13145" and asset["name"] == "llama-b13145-bin-win-cpu-x64.zip"
    assert priprav_ai.find_asset(releases, [r"bin-nic\.zip$"]) == (None, None)
