from softwareworkbench.cli import main


def test_capabilities_command(capsys):
    assert main(["capabilities"]) == 0
    assert "pydantic" in capsys.readouterr().out


def test_specify_command(capsys):
    assert main(["specify", "Build a workflow."]) == 0
    assert "PURPOSE: Build a workflow." in capsys.readouterr().out


def test_health_command(capsys):
    assert main(["health"]) == 0
    assert '"status": "ok"' in capsys.readouterr().out


def test_package_module_entry_point_exists():
    from pathlib import Path
    import softwareworkbench

    assert (Path(softwareworkbench.__file__).parent / "__main__.py").exists()
