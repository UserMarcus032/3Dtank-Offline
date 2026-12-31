from pathlib import Path
import json
import runpy
import sys
import tempfile
from types import SimpleNamespace

source = Path(sys.argv[1] if len(sys.argv) > 1 else 'localgame.py').resolve()
e = SimpleNamespace(**runpy.run_path(str(source)))
catalog = json.loads((source.parent / 'parts-catalog.json').read_bytes())
depot = e.load_depot(e.default_depot_path())
evolution_materials = {rule[-2] for tank in catalog['_evolution'].values() for rule in tank.values()}
research_materials = {material for _, _, material, count in e.SPECIAL_PURCHASE.values() if count}
assert len(e.BLUEPRINT_SHOP) == 21
assert set(e.BLUEPRINT_SHOP) <= evolution_materials | research_materials
assert e.GIFT_SHOP[920008][4:8] == (50, 15, 9011, 1)
blueprints = {940000 + item for item in e.BLUEPRINT_SHOP}
pages = {e.required_field(record, 1, 0): {
    value for field, wire, value, _ in e.protobuf_fields(record) if (field, wire) == (2, 0)
} for field, wire, record, _ in e.protobuf_fields(e.gift_shop_pages()[4:])
    if (field, wire) == (1, 2)}
assert blueprints | {920008} <= pages[2]
assert not blueprints & (pages[3] | pages[4])

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / 'save.json'

    def load():
        return e.DepotPartsState(depot, path, catalog)

    state = load()
    state.crew['members'] = {}
    state.balances = (1, 300000, 1)
    out = []

    def reject(sku):
        before = e.deepcopy((state.crew, state.balances, state.medals,
                             state.shop_bought, state.shop_items))
        try:
            state.buy_gift(sku, out.append)
        except (ValueError, OSError):
            pass
        else:
            raise AssertionError(f'SKU {sku} should have been rejected')
        assert before == (state.crew, state.balances, state.medals,
                          state.shop_bought, state.shop_items)

    state.refresh_shop_day()
    state.crew['capacity'] = 0
    reject(933530)
    state.crew['capacity'] = 200
    save = state.save

    def fail():
        raise OSError('test save failure')

    state.save = fail
    reject(933530)
    reject(948042)
    state.save = save

    baseline_medals = state.medals
    expected_stock = {}
    spending = 0
    for sku in sorted(blueprints | {920007, 920008, 920009}
                      | {930000 + std for std, _ in e.SHOP_CREW.values()}):
        _, _, _, currency, price, limit, reward, amount = e.GIFT_SHOP[sku]
        assert currency == 2
        for _ in range(limit):
            out.clear()
            state.buy_gift(sku, out.append)
            spending += price
            if reward in e.SHOP_CREW:
                assert any(pkt[2:4] == bytes([40, 1]) for pkt in out)
                assert list(state.crew['members'].values())[-1]['std'] == sku - 930000
            elif reward != 7:
                expected_stock[str(reward)] = expected_stock.get(str(reward), 0) + amount
                assert any(pkt[2] == 39 for pkt in out)
        reject(sku)

    state = load()
    assert len(state.crew['members']) == 28
    assert state.balances[1] == 300000 - spending
    assert state.medals == baseline_medals + 1000
    assert state.shop_items == expected_stock
    assert state.shop_items['9011'] == 15
    assert state.shop_items['8024'] == 100
    assert state.shop_items['8042'] == 10
    reject(920008)
    reject(948042)
    state.shop_day = '2000-01-01'
    state.buy_gift(948042, out.append)
    assert state.shop_bought == {'948042': 1}
    state.balances = (0, 0, 0)
    reject(920007)
print('PASS: diamond page, 15 boxes, 21 blueprints, limits, stock, reset, rollback')
