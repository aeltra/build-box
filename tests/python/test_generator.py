# -*- encoding: utf-8 -*-

import os
import pwd
import stat

import pytest

from aeltra.buildbox import generator as generator_module
from aeltra.buildbox.generator import BuildBoxGenerator
from aeltra.buildbox.misc.paths import Paths
from aeltra.osimage import generator as image_gen_module


@pytest.fixture
def generator(monkeypatch, tmp_path):
    """A generator whose base class does nothing and caches under tmp."""
    monkeypatch.setattr(
        generator_module.ImageGenerator, "prepare", lambda self, sysroot: None
    )
    monkeypatch.setattr(
        Paths, "cache_dir", staticmethod(lambda: str(tmp_path / "cache"))
    )
    monkeypatch.setattr(
        Paths, "homedir", staticmethod(lambda: str(tmp_path / "home"))
    )
    return BuildBoxGenerator(
        "mybox", release="ollie", arch="s390x", libc="musl"
    )


def write_auth_file(tmp_path):
    auth_file = tmp_path / "home" / ".aeltra" / "auth.conf"
    auth_file.parent.mkdir(parents=True)
    auth_file.write_text("machine example.org login token password s3cret\n")
    auth_file.chmod(0o600)
    return auth_file


@pytest.fixture
def sysroot(tmp_path):
    root = tmp_path / "sysroot"
    (root / "etc").mkdir(parents=True)
    return root


def mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def test_the_image_generator_makes_the_root_a_build_box_target(generator):
    # It writes /etc/target before the first package is installed.
    assert generator._build_box_target == "mybox"


@pytest.fixture
def full_prepare(monkeypatch, tmp_path):
    """Prepare a fresh root with the image generator's own steps, aept
    left out. Gives the root and what /etc/target held when aept ran."""
    root = tmp_path / "fresh"
    root.mkdir()
    seen = []

    def run(sysroot, prog, cmd, **kwargs):
        seen.append((root / "etc" / "target").read_text())

    monkeypatch.setattr(
        Paths, "cache_dir", staticmethod(lambda: str(tmp_path / "cache"))
    )
    monkeypatch.setattr(
        Paths, "homedir", staticmethod(lambda: str(tmp_path / "home"))
    )
    monkeypatch.setattr(image_gen_module.Subprocess, "run", staticmethod(run))
    monkeypatch.setattr(
        image_gen_module.ImageGenerator, "_lookup_sources",
        lambda self, *args: []
    )

    def prepare():
        BuildBoxGenerator(
            "mybox", release="ollie", arch="s390x", libc="musl"
        ).prepare(str(root))
        return root, seen
    #end inline function

    return prepare


def test_prepare_writes_the_target_description(full_prepare):
    root, seen = full_prepare()

    lines = seen[0].splitlines()
    assert lines[0] == "TARGET_ID=mybox"
    assert "TARGET_MACHINE=s390x" in lines
    assert any(l.startswith("TARGET_TYPE=") for l in lines)
    assert any(l.startswith("TOOLS_TYPE=") for l in lines)


def test_prepare_creates_a_private_per_target_home(generator, sysroot):
    generator.prepare(str(sysroot))

    user = pwd.getpwuid(os.getuid()).pw_name
    assert mode(sysroot / "home") == 0o755
    assert mode(sysroot / "home" / user) == 0o700


def test_prepare_points_the_package_cache_into_the_real_home(
        generator, sysroot, tmp_path):
    generator.prepare(str(sysroot))

    user = pwd.getpwuid(os.getuid()).pw_name
    link = sysroot / ".pkg-cache"
    assert os.readlink(link) == "/home/{}/RealHome/.aeltra/cache/aeltra/pkg-cache/ollie/s390x/musl".format(user)
    assert os.path.isdir(tmp_path / "cache" / "aeltra" / "pkg-cache" / "ollie" / "s390x" / "musl")


def test_prepare_leaves_an_existing_package_cache_link_alone(generator, sysroot):
    (sysroot / ".pkg-cache").symlink_to("/somewhere/else")

    generator.prepare(str(sysroot))

    assert os.readlink(sysroot / ".pkg-cache") == "/somewhere/else"


def test_aept_is_told_where_the_cache_is(generator, tmp_path):
    cache = str(tmp_path / "cache" / "aeltra" / "pkg-cache" / "ollie" / "s390x" / "musl")
    assert generator._aept_options("/unused") == ["--cache-dir", cache]
    assert generator._host_env("/unused") == {"AEPT_CACHE_DIR": cache}


def test_aept_is_given_the_auth_file_when_there_is_one(generator, tmp_path):
    auth_file = write_auth_file(tmp_path)
    cache = str(
        tmp_path / "cache" / "aeltra" / "pkg-cache" / "ollie" / "s390x" /
        "musl"
    )

    assert generator._aept_options("/unused") \
        == ["--cache-dir", cache, "--auth-file", str(auth_file)]
    assert generator._host_env("/unused") == {"AEPT_CACHE_DIR": cache}


def test_the_auth_file_is_not_written_into_the_sysroot(
        full_prepare, tmp_path):
    write_auth_file(tmp_path)

    sysroot, seen = full_prepare()

    # Symlinks point into the target, like .pkg-cache, and dangle here.
    files = [
        os.path.join(d, f) for d, _, names in os.walk(sysroot) for f in names
        if not os.path.islink(os.path.join(d, f))
    ]
    assert files
    leaked = [f for f in files if "s3cret" in open(f, errors="replace").read()]
    assert leaked == []


def test_the_aept_configuration_template_uses_the_shared_cache():
    conf = BuildBoxGenerator.AEPT_CONFIG_TEMPLATE
    assert "option cache_dir /.pkg-cache" in conf
    assert "option clean_cache no" in conf
    assert "option ignore_ownership 1" in conf


def test_the_target_keeps_the_sources_in_build_box_s_configuration(
        generator, monkeypatch, tmp_path):
    from aeltra.distro.config.distroinfo import DistroInfo, Source

    def sources(self, **kwargs):
        return [
            Source("{}-{}".format(r, p), r, p, "https://m/{}/{}".format(r, p))
            for r in kwargs["repositories"] for p in kwargs["pockets"]
        ]

    monkeypatch.setattr(DistroInfo, "repository_sources", sources)
    root = tmp_path / "root"
    (root / "etc" / "aept").mkdir(parents=True)

    generator.finalize_aept_config(str(root), repositories=["extended"])

    conf = (root / "etc" / "aept" / "aept.conf").read_text()
    assert "src/gz core-main https://m/core/main" in conf
    assert "src/gz extended-main https://m/extended/main" in conf
    assert "option cache_dir /.pkg-cache" in conf
    assert "option clean_cache no" in conf
