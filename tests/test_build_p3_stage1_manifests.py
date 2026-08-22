from experiments.build_p3_stage1_manifests import TYPE_ORDER, build


def test_stage1_manifests_are_development_only_and_stratified():
    long_manifest, locomo_manifest = build()

    assert long_manifest["freeze_boundary"]["development_only"] is True
    assert long_manifest["freeze_boundary"]["main_test_allowed"] is False
    assert set(long_manifest["strata"].values()) == set(TYPE_ORDER)
    assert len(long_manifest["ids"]) == len(set(long_manifest["ids"]))

    assert locomo_manifest["freeze_boundary"]["development_only"] is True
    assert locomo_manifest["freeze_boundary"]["main_test_allowed"] is False
    assert set(locomo_manifest["categories"].values()) == {1, 2, 3, 4, 5}
    assert set(locomo_manifest["conversations"]) == {"conv-26", "conv-30"}
