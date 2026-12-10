from sandbox.testing._artifacts import ArtifactStore


def test_artifact_paths_are_registered_and_contained(tmp_path):
    store = ArtifactStore(tmp_path)
    run_id = "trun_" + "a" * 24
    assert store.path(run_id, "video.mp4") == (tmp_path / "testing-reports" / run_id / "video.mp4").resolve()
    assert store.path(run_id, "../factory.db") is None
    assert store.path("../bad", "video.mp4") is None
