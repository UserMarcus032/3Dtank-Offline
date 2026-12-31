import json
import runpy
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

source = Path(sys.argv[1] if len(sys.argv) > 1 else 'localgame.py').resolve()
e = SimpleNamespace(**runpy.run_path(str(source)))
catalog = json.loads((source.parent / 'parts-catalog.json').read_bytes())
depot = e.load_depot(e.default_depot_path())
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / 'save.json'
    state = e.DepotPartsState(depot, path, catalog)
    state.balances = 80, 100, 30

    def battle():
        packets = []
        conn = e.Conn(None, 3, 1, None, SimpleNamespace(write=lambda **kw: None),
                      arena=('full', 52, 0), arena_appear=1, parts_state=state)
        conn.send = lambda packet, **_: packets.append(packet)
        conn.arena_loadout = state.battle_loadout('3')
        conn.arena_loadout['requested_mode'] = 3
        conn.configure_map(0)
        conn.setup_practice_bots()
        assert conn.arena[1] == 52 and conn.map_mode == 3 and conn.bio_duration == 300
        assert conn.flag_center is None and len(conn.practice_bots) == 5
        conn.practice_player_hp = conn.arena_loadout['prop'][0]
        conn.practice_battle_deadline = time.monotonic() + 300
        return conn, packets

    for i in range(20):
        match, packets = battle()
        assert match.biochemical_alive() == (6, 0)
        goals = list(match.bio_spread_targets.values())
        assert len(set(goals)) == 5
        assert all(e.planar_distance(a, b) >= 10 for i, a in enumerate(goals) for b in goals[:i])

    now = time.monotonic()
    match, packets = battle()
    match.transform_biochemical(1, 0, now)
    assert match.biochemical_alive() == (5, 1)
    match.arena_active.set()
    target = next(bot.index for bot in match.practice_bots.values()
                  if bot.index != 1 and e.planar_distance(match.practice_bots[1].position, bot.position) <= e.BIO_REACH
                  and match.practice_geometry.clear_path(match.practice_bots[1].position, bot.position))
    assert match.practice_stats(1)['prop'][2] == 3000
    assert match.apply_biochemical_contact(1, target, now + .5)
    assert not match.apply_biochemical_contact(1, target, now + 3.49)
    assert match.apply_biochemical_contact(1, target, now + 3.5)
    assert match.bio_hits[target][0] == 2
    assert abs(match.bio_hits[target][1] - (now + 33.5)) < .001
    assert match.apply_biochemical_contact(1, target, now + 34)
    assert match.bio_hits[target][0] == 1
    assert match.apply_biochemical_contact(1, target, now + 37)
    assert match.apply_biochemical_contact(1, target, now + 40)
    assert match.bio_hits[target][0] == 3 and 2691 in match.practice_bots[target].visuals
    assert match.practice_camp(target) == 1 and match.biochemical_alive() == (5, 1)
    assert not match.apply_biochemical_contact(1, target, now + 41)
    match.tick_biochemical_infection(now + 100)
    assert match.practice_camp(target) == 1 and match.bio_hits[target][0] == 3
    assert match.apply_biochemical_contact(1, target, now + 101)
    assert match.practice_camp(target) == 2 and match.biochemical_alive() == (4, 2)
    assert not match.apply_biochemical_contact(1, target, now + 104)
    assert match.practice_winning_camp() == 1

    # Different infected attackers contribute to the final federal tank.
    match, packets = battle()
    final = 5
    attacker = next(bot for bot in match.practice_bots.values()
                    if bot.index != final and e.planar_distance(bot.position, match.practice_bots[final].position)
                    <= e.BIO_REACH and match.practice_geometry.clear_path(bot.position, match.practice_bots[final].position))
    for index in (0, *match.practice_bots):
        if index != final:
            match.transform_biochemical(index, 0, now)
    assistant = next(bot for bot in match.practice_bots.values() if bot.index not in (final, attacker.index))
    assistant.position = attacker.position
    assert match.biochemical_alive() == (1, 5)
    assert match.apply_biochemical_contact(attacker.index, final, now + .5)
    assert not match.apply_biochemical_contact(assistant.index, final, now + .5001)
    assert match.apply_biochemical_contact(assistant.index, final, now + .75)
    assert match.bio_hits[final][0] == 2
    assert not match.apply_biochemical_contact(attacker.index, final, now + 1)
    assert match.apply_biochemical_contact(attacker.index, final, now + 3.5)
    assert match.biochemical_alive() == (1, 5)
    match.tick_biochemical_infection(now + 40)
    assert match.biochemical_alive() == (1, 5) and match.bio_hits[final][0] == 3
    assert match.apply_biochemical_contact(assistant.index, final, now + 41)
    assert match.biochemical_alive() == (0, 6)
    assert match.practice_winning_camp() == 2

    for stage, expected in ((1, 2), (2, 3)):
        upgraded, _ = battle()
        upgraded.transform_biochemical(1, 0, now)
        upgraded.transform_biochemical(1, stage, now)
        victim = next(bot for bot in upgraded.practice_bots.values()
                      if bot.index != 1 and e.planar_distance(bot.position, upgraded.practice_bots[1].position) <= e.BIO_REACH
                      and upgraded.practice_geometry.clear_path(upgraded.practice_bots[1].position, bot.position))
        assert upgraded.apply_biochemical_contact(1, victim.index, now + 1)
        assert upgraded.bio_hits[victim.index][0] == expected
        assert victim.camp == 1
        upgraded.tick_biochemical_infection(now + 32)
        if stage == 1:
            assert victim.index not in upgraded.bio_hits
            assert upgraded.apply_biochemical_contact(1, victim.index, now + 33)
            assert upgraded.bio_hits[victim.index][0] == expected
            assert upgraded.apply_biochemical_contact(1, victim.index, now + 36)
            assert victim.camp == 1 and upgraded.bio_hits[victim.index][0] == 3
            assert upgraded.apply_biochemical_contact(1, victim.index, now + 39)
        else:
            assert upgraded.apply_biochemical_contact(1, victim.index, now + 33)
        assert victim.camp == 2

    # Preparation allows movement and delays both fire and the first transformation.
    prep, packets = battle()
    assert not prep.practice_player_can_fire(now)
    elapsed = [0.]
    moves = []
    globals_ = e.Conn.run_biochemical_preparation.__globals__
    original_time = globals_["time"]
    prep.connection_closed = SimpleNamespace(
        is_set=lambda: False, wait=lambda timeout: elapsed.__setitem__(0, elapsed[0] + timeout))
    prep.move_practice_bot = lambda bot, *args, **kw: moves.append((bot.index, kw['search_goal']))
    globals_["time"] = SimpleNamespace(monotonic=lambda: elapsed[0])
    try:
        assert prep.run_biochemical_preparation()
    finally:
        globals_["time"] = original_time
    assert elapsed[0] == 10 and dict(moves) == prep.bio_spread_targets and prep.biochemical_alive() == (6, 0)
    assert not prep.bio_forms and not prep.arena_active.is_set()
    assert any(tuple(packet[2:4]) == (254, 1) for packet in packets)

    # A wall or a forged out-of-range contact cannot apply infection.
    bot = match.practice_bots[1]
    position = bot.position
    bot.position = (position[0] + 60, position[1], position[2])
    assert not match.apply_biochemical_contact(1, 0, now + 6)
    bot.position = position

    match, packets = battle()
    match.transform_biochemical(0, 0, now)
    assert match.player_camp == 2 and match.biochemical_alive() == (5, 1)
    assert any(tuple(packet[2:4]) == (52, 2) for packet in packets)
    loadout = match.arena_loadout
    original = state.calculate_battle_loadout(str(loadout['standard']), 0, (), {}, {})
    assert all(loadout['prop'][prop] == original['prop'][prop] for prop in (0, 3, 4, 5, 18, 19, 20))
    assert loadout['parts'] == () and not loadout['crew'] and not loadout['items']
    match.arena_active.set()
    match.practice_player_hp //= 2
    match.purchase_biochemical_upgrade(e.pb_uint(1, 2))
    assert match.bio_forms[0] == 0 and state.balances[1] == 100
    match.purchase_biochemical_upgrade(e.pb_uint(1, 1))
    assert match.bio_forms[0] == 1 and state.balances[1] == 80
    assert abs(match.practice_player_hp / match.arena_loadout['prop'][0] - .5) < .001
    match.purchase_biochemical_upgrade(e.pb_uint(1, 1))
    assert state.balances[1] == 80
    saved = state.save
    def fail_save():
        raise OSError('test')
    state.save = fail_save
    match.purchase_biochemical_upgrade(e.pb_uint(1, 2))
    assert state.balances[1] == 80 and match.bio_forms[0] == 1
    state.save = saved
    match.purchase_biochemical_upgrade(e.pb_uint(1, 2))
    assert match.bio_forms[0] == 2 and state.balances[1] == 30
    match.purchase_biochemical_upgrade(e.pb_uint(1, 2))
    assert state.balances[1] == 30
    assert e.DepotPartsState(depot, path, catalog).balances == (80, 30, 30)
    assert e.next_match({'last': 83}, 3) == (0, {'last': 83})
    for index in match.practice_bots:
        match.transform_biochemical(index, 0, now)
    assert match.practice_winning_camp() == 2
    assert match.practice_settlement_frame()[2:4] == bytes((42, 1))
    # Exercise the bot movement and the server's transformed-player shot path.
    match, packets = battle()
    match.transform_biochemical(0, 0, now - 2)
    match.arena_active.set()
    target = min(match.practice_bots, key=lambda index: e.planar_distance(
        match.practice_player_position, match.practice_bots[index].position))
    impact = e.encode_arena_position(match.practice_bots[target].position)
    shot = (e.pb_uint(1, 1) + e.pb_uint(2, target) + e.pb_bytes(3, impact)
            + e.pb_float(4, 0) + e.pb_uint(5, 0) + e.pb_uint(6, 0))
    confirm = e.pb_uint(1, target) + e.pb_uint(2, 0) + e.pb_uint(3, 0) + e.pb_bytes(5, impact)
    globals_ = e.Conn.handle_arena_shot.__globals__
    original_time = globals_["time"]
    simulated = [now]
    globals_["time"] = SimpleNamespace(monotonic=lambda: simulated[0])
    try:
        # A miss also uses the 3-second reload. The next admitted shot can infect.
        miss = (e.pb_uint(1, 0) + e.pb_uint(2, 0xffffffff) + e.pb_bytes(3, impact)
                + e.pb_float(4, 0) + e.pb_uint(5, 0) + e.pb_uint(6, 0))
        match.handle_arena_shot(miss)
        simulated[0] = now + 2.9
        match.handle_arena_shot(shot)
        match.handle_practice_hit(confirm)
        assert target not in match.bio_hits and match.practice_shots == 1
        simulated[0] = now + 3
        match.handle_arena_shot(shot)
        match.handle_practice_hit(confirm)
    finally:
        globals_["time"] = original_time
    assert match.bio_hits[target][0] == 1 and match.practice_hits == 1
    nearest = match.practice_bots[target]
    starting_distance = e.planar_distance(nearest.position, match.practice_player_position)
    for step in range(16):
        match.tick_biochemical_federal(nearest, now + 1 + step * .1, .1)
    assert e.planar_distance(nearest.position, match.practice_player_position) > starting_distance
    match.transform_biochemical(target, 0, now)
    for index, bot in match.practice_bots.items():
        match.tick_practice_bot(bot, now + 1, .1)
    assert not match.request_practice_revive()
    # Threats at cannon range already trigger active withdrawal.
    distant, _ = battle()
    target = distant.practice_bots[1]
    a = distant.practice_player_position
    geo = distant.practice_geometry
    positions = [(a[0] + dx, a[1], a[2] + dz) for dx in range(-58, 59, 3) for dz in range(-58, 59, 3)]
    target.position = next(point for point in positions
                           if 36 < e.planar_distance(a, point) < 56
                           and all(6 < coordinate < distant.map_width - 6 for coordinate in (point[0], point[2]))
                           and geo.clear_path(point, point, 2) and geo.clear_path(a, point, 2))
    distant.transform_biochemical(0, 0, now)
    original = e.planar_distance(target.position, a)
    distant.tick_biochemical_federal(target, now + 1, .1)
    assert target.navigation_goal is not None
    assert e.planar_distance(target.navigation_goal, a) > original
print('PASS map 052, 300 seconds, both spawn sides, 3-second shots, persistent heavy stage, upgrade infection strength, shared final infection, distinct warm-up routes, close and early federal retreat, native stats, upgrade and settlement')
