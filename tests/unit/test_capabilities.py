from quivra.capabilities import ViewCapability


def test_view_capability_enum_members():
    # Verify key members exist
    assert ViewCapability.ITERATES_OVER_COLUMNS in ViewCapability
    assert ViewCapability.PROVIDES_FULL_DATASOURCE in ViewCapability
    assert ViewCapability.ACCEPTS_DATASOURCE_GROUPING in ViewCapability


def test_view_capability_str():
    # Verify string representation
    cap = ViewCapability.ITERATES_OVER_COLUMNS
    assert str(cap) == "ITERATES_OVER_COLUMNS"
    assert cap.name == "ITERATES_OVER_COLUMNS"
