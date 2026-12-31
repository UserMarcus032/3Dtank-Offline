import json
from pathlib import Path
import runpy
import sys
import tempfile

base = Path(__file__).resolve().parent
source = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else base / "localgame.py"
game = runpy.run_path(str(source))
depot = game["load_depot"](game["default_depot_path"]())
catalog = json.loads((source.parent / "parts-catalog.json").read_bytes())
field = game["required_field"]
assert set(game["TASK_TANK_ITEMS"].values()) <= catalog["_battle"]["tanks"].keys()
assert {str(standard) for standard in game["TASK_CREW_ITEMS"].values()} <= catalog["_crew"]["members"].keys()

with tempfile.TemporaryDirectory() as tmp:
    save_path = Path(tmp) / "state.json"

    def load():
        return game["DepotPartsState"](depot, save_path, catalog)

    def stock(state, standard):
        return next((
            (field(record, 1, 2), field(record, 4, 0))
            for number, wire, record, _ in game["protobuf_fields"](state.warehouse_frame()[4:])
            if (number, wire) == (2, 2) and field(record, 3, 0) == standard
        ), (None, 0))

    def use(state, standard, count, *, displayed_reward=None):
        packets = []
        state.warehouse_transaction(False, 0, stock(state, standard)[0], count, packets.append)
        if displayed_reward:
            popup = next(packet for packet in packets if tuple(packet[2:4]) == (69, 4))
            assert [(field(row, 1, 0), field(row, 2, 0))
                    for number, wire, row, _ in game["protobuf_fields"](popup[4:])
                    if (number, wire) == (1, 2)] == [displayed_reward]
        return [tuple(packet[2:4]) for packet in packets]

    state = load()
    state.crew = {**state.crew, "members": {}}
    state.owned_tanks = {instance: standard for instance, standard in state.owned_tanks.items()
                         if standard not in {"27", "196", "69", "139"}}
    # Simulate only these models being absent from the starting garage fixture.
    clean_depot = []
    for stage, packet in depot:
        if tuple(packet[2:4]) == (35, 0):
            body = b"".join(raw for number, wire, record, raw in game["protobuf_fields"](packet[4:])
                            if (number, wire) != (1, 2) or field(record, 2, 0) not in {27, 196, 69, 139})
            packet = game["frame"](35, 0, body)
        clean_depot.append((stage, packet))
    depot = clean_depot
    state.balances = (1000, 2000, 3000)

    for standard, count in ((6012, 3), (6004, 1), (7018, 3), (7056, 2), (7017, 2), (11007, 2)):
        state.add_warehouse_item(standard, count)
    assert (40, 1) in use(state, 6012, 2)
    assert (40, 1) in use(state, 6004, 1)
    assert stock(state, 6012)[1] == 1
    assert sorted(member["std"] for member in state.crew["members"].values()) == [3401, 3505, 3505]
    state.crew["capacity"] = len(state.crew["members"])
    try:
        use(state, 6012, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("Full roster accepted a card")
    assert stock(state, 6012)[1] == 1

    assert (35, 1) in use(state, 7018, 2, displayed_reward=(4, 5000))
    assert state.balances == (1000, 7000, 3000)
    assert (35, 1) not in use(state, 7018, 1, displayed_reward=(4, 5000))
    assert state.balances == (1000, 12000, 3000)
    assert (35, 1) in use(state, 7056, 2, displayed_reward=(5, 45000))
    assert state.balances == (1000, 12000, 48000)
    assert (35, 1) in use(state, 7017, 2, displayed_reward=(4, 5000))
    assert state.balances == (1000, 17000, 48000)
    assert (35, 1) in use(state, 11007, 1)
    assert "139" in state.reward_tank_expires
    try:
        use(state, 11007, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("Duplicate rental granted full-price currency")
    assert stock(state, 11007)[1] == 1

    again = load()
    assert again.balances == state.balances
    assert {"27", "196", "69", "139"} <= again.purchased_tanks
    assert again.crew["members"] == state.crew["members"]
    assert stock(again, 7018)[1] == 0
    assert stock(again, 6012)[1] == 1

    again.add_warehouse_item(7018, 1)
    before = again.balances
    again.save = lambda: (_ for _ in ()).throw(OSError("test save failure"))
    try:
        use(again, 7018, 1)
    except OSError:
        pass
    else:
        raise AssertionError("Expected save failure")
    assert again.balances == before
    assert stock(again, 7018)[1] == 1
print("PASS: roster, capacity, both currencies, first unlock, rental, reload, rollback")
