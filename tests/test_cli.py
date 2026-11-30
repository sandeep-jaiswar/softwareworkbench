from softwareworkbench.cli import main


def test_capabilities_command(capsys):
    assert main(["capabilities"]) == 0
    assert "pydantic" in capsys.readouterr().out


def test_specify_command(capsys):
    assert main(["specify", "Build a workflow."]) == 0
    assert "PURPOSE: Build a workflow." in capsys.readouterr().out
