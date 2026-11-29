from aimlab.state.bus import LatestSlot, SnapshotBus


def test_latest_slot_overwrites_and_counts_drops():
    s = LatestSlot[int]()
    assert s.get() is None
    s.put(1)
    s.put(2)
    s.put(3)
    assert s.dropped == 2
    assert s.peek() == 3
    assert s.get() == 3
    assert s.get() is None


def test_snapshot_bus_keeps_last():
    b = SnapshotBus[str]()
    assert b.latest() is None
    b.publish("a")
    b.publish("b")
    assert b.latest() == "b"
