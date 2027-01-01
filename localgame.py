import argparse
from copy import deepcopy
import json
import math
import random
import os
from pathlib import Path
import socket
import socketserver
import struct
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from functools import lru_cache
from map_runtime import BIOCHEMICAL_ENTRY, ENCOUNTER_ENTRY, next_match, select_match, terrain
from practice_world import (HeavyCoverPlan, PracticeBot, angle_delta, angle_to, footprint_gap, hull_footprint,
                            map052_geometry, planar_distance, subtract, vehicle_fraction)

# ── 帧与 protobuf（手写，不引第三方库）─────────────────────────────────

MIN_LEN = 4
MAX_LEN = 262144

# Historical June activity tiers. Keys are labels for free offline rewards.
SUPPLY_TIERS = {
    "6": (1080, 60, 0), "10": (1860, 100, 0), "30": (5760, 310, 0),
    "50": (9900, 520, 0), "100": (20400, 1050, 0),
    "200": (42000, 2160, 0), "500": (108000, 5500, 0),
}
SUPPLY_PACK_ID_BASE = 910000
COIN_EXCHANGE_ID_BASE = 911000
# Recharge-panel reference screenshot. Entries are diamonds, base coins, bonus coins.
COIN_EXCHANGES = (
    (20, 1404, 0), (50, 3510, 0), (100, 7020, 600),
    (150, 10530, 1170), (200, 14040, 1800),
)

# 2014-09-25 channel maintenance announcement:
# https://www.9game.cn/tksj3/271783.html
# (name, description, icon, currency type, price, daily limit, reward ID, amount)
GIFT_SHOP = {
    920001: ("合金大礼包", "获得150合金", 342, 2, 30, 20, 5, 150),
    920002: ("炮弹大礼包", "含燃烧弹×8、高爆弹×8、修理箱×4", 418, 3, 500, 2, 9013, 1),
    # 2026-12-01 13:20 应先生要求补一个大额合金包：2000 钻换 30000 合金，每日 2 份。
    # currency=2 是钻石（balances[1]），reward=5 是「直接加合金」那一路（balances[2]），
    # 图标沿用 342（合金大礼包那颗），分页按 currency 落在钻石页。
    920003: ("超级合金大礼包", "获得30000合金", 342, 2, 2000, 2, 5, 30000),
    # Offline ticket packs. One pack funds one ten-shot round.
    920004: ("普通打靶弹礼包", "普通打靶场使用，含初级打靶弹×10", 343, 1, 5000, 10, 8021, 10),
    920005: ("黄金打靶弹礼包", "黄金打靶场使用，含中级打靶弹×10", 344, 2, 200, 10, 8022, 10),
    920006: ("钻石打靶弹礼包", "钻石打靶场使用，含高级打靶弹×10", 345, 2, 500, 10, 8023, 10),
    920007: ("炮弹大礼包", "含燃烧弹×8、高爆弹×8、修理箱×4", 418, 2, 20, 5, 9013, 1),
    920008: ("新三坦图纸宝箱", "开启获得50合金和一张随机新三坦图纸", 418, 2, 50, 15, 9011, 1),
    920009: ("进阶勋章", "获得100枚进阶勋章，用于成员进阶", 467, 2, 800, 10, 7, 100),
}


# Sell only blueprints consumed by the current evolution or tank purchase rules.
BLUEPRINT_SHOP = {
    # Item: (name, icon, diamonds per pack, units per pack, daily packs)
    8009: ("喷火BT-SV设计图", 438, 60, 1, 10),
    8010: ("喷火3号A型设计图", 438, 60, 1, 10),
    8011: ("喷火蝉式设计图", 438, 60, 1, 10),
    8013: ("哈其开斯H35设计图", 438, 60, 1, 10),
    8014: ("AMX 40设计图", 438, 60, 1, 10),
    8015: ("AMX ELC设计图", 438, 60, 1, 10),
    8017: ("重型火炮SU-18设计图", 438, 60, 1, 10),
    8018: ("重型火炮SU-26设计图", 438, 60, 1, 10),
    8019: ("重型火炮SU-8设计图", 438, 60, 1, 10),
    8024: ("初级低精密设计图", 500, 100, 10, 10),
    8025: ("高级低精密设计图", 500, 150, 10, 10),
    8027: ("初级中精密设计图", 501, 100, 10, 10),
    8028: ("高级中精密设计图", 501, 150, 10, 10),
    8030: ("初级高精密设计图", 502, 100, 10, 10),
    8031: ("高级高精密设计图", 502, 150, 10, 10),
    8040: ("钢铁喷火貂蝉设计图", 438, 80, 1, 10),
    8041: ("T69(弹夹型)设计图", 438, 80, 1, 10),
    8042: ("火炮油罐车设计图", 438, 80, 1, 10),
    8043: ("地狱火改I设计图", 438, 80, 1, 10),
    8044: ("地狱火改II设计图", 438, 80, 1, 10),
    8045: ("地狱火改III设计图", 438, 80, 1, 10),
}
for item, (name, icon, price, count, limit) in BLUEPRINT_SHOP.items():
    usage = "用于研发坦克" if item >= 8040 else "用于坦克进阶"
    GIFT_SHOP[940000 + item] = (name, f"每份{count}张，{usage}", icon, 2, price, limit, item, count)

# Original shop preview item -> crew standard. Deliver the member directly.
SHOP_CREW = {
    6002: (3409, "朱可夫(强)"),
    6005: (3500, "铁木辛格(强)"),
    6006: (3501, "崔可夫(强)"),
    6008: (3503, "巴顿(强)"),
    6009: (3504, "麦克阿瑟(强)"),
    6012: (3505, "冯·博克(强)"),
    6028: (3521, "米斯特罗夫(强)"),
    6029: (3522, "利斯特(强)"),
    6030: (3523, "巴巴贾尼扬(强)"),
    6032: (3525, "科涅夫(强)"),
    6034: (3527, "汉斯·瓦伦丁(强)"),
    6010: (3407, "古德里安(神)"),
    6011: (3408, "曼施坦因(神)"),
    6035: (3528, "马歇尔(神)"),
    6036: (3529, "罗科索夫斯基(神)"),
    6037: (3530, "隆美尔(神)"),
    6043: (3532, "图哈切夫斯基(神)"),
}

for preview, (standard, name) in SHOP_CREW.items():
    price, limit = (9999, 1) if name.endswith("(神)") else (3000, 2)
    GIFT_SHOP[930000 + standard] = (name, "购买后直接加入成员列表，初始等级1级",
                                    366, 2, price, limit, preview, 1)

CANNON_PACK_ITEMS = {1101: 8, 1102: 8, 2050: 4}
# Offline shop prices in coins. The original shop inventory and buy prices were server data.
AMMO_SHOP_PRICES = {
    1000: 1000, 1010: 3000, 1020: 3000, 1030: 1000, 1040: 1200, 1050: 1500,
    1100: 1000, 1101: 1000, 1102: 1000,
    2000: 1000, 2040: 3000, 2050: 1000, 2090: 1000, 3000: 3000,
}
MEDAL_BOX = 9025
DAILY_MEDAL_BOXES = 3
WAREHOUSE_BOX_REWARDS = {
    MEDAL_BOX: {7: 5},
    9001: {2000: 1, 1000: 1, 1101: 1},
    9005: {2000: 1, 1102: 1, 1101: 1},
    9013: CANNON_PACK_ITEMS,
    9017: CANNON_PACK_ITEMS,
}
WAREHOUSE_FIXED_REWARDS_ONLY = {9001, 9005}
# Original warehouse reward item IDs and their matching standard member/tank IDs.
TASK_CREW_ITEMS = {
    **{item: std for item, (std, _) in SHOP_CREW.items()},
    6000: 1404, 6001: 1303, 6003: 3401, 6004: 3401, 6007: 3502,
    6013: 1402, 6014: 2402, 6015: 3404, 6016: 2404, 6017: 2401,
    6018: 1401, 6019: 1404, 6020: 3402, 6021: 3401, 6022: 2402,
    6023: 1402, 6024: 3404, 6025: 1301, 6026: 3301, 6027: 2301,
    6031: 3524, 6033: 3526, 6038: 1204, 6039: 2203, 6040: 3305,
    6041: 2304, 6042: 1301, 6517: 3106,
    **dict.fromkeys(range(6044, 6060), 3502),
    **{6501 + i: 5001 + i for i in range(8)},
    **{6509 + i: 5101 + i for i in range(8)},
    **{6518 + i: 5109 + i for i in range(8)},
}
TASK_TANK_ITEMS = {
    7000: "65", 7004: "125", 7005: "127", 7006: "124", 7007: "126",
    7008: "128", 7009: "129", 7010: "130", 7011: "131", 7012: "134",
    7013: "122", 7014: "123", 7015: "103", 7016: "118", 7017: "69",
    7018: "27", 7019: "28", 7020: "35", 7021: "107", 7022: "31",
    7023: "104", 7024: "111", 7025: "73", 7026: "133", 7027: "132",
    7028: "36", 7029: "74", 7030: "66", 7031: "112", 7032: "700",
    7033: "701", 7034: "702", 7035: "703", 7036: "704", 7037: "705",
    7038: "706", 7039: "707", 7040: "708", 7041: "709", 7042: "710",
    7043: "711", 7044: "712", 7045: "186", 7046: "187", 7047: "189",
    7048: "190", 7049: "191", 7050: "192", 7051: "188", 7052: "185",
    7053: "193", 7054: "194", 7055: "195", 7056: "196", 7057: "197",
    7058: "198", 7059: "199", 7060: "321", 7061: "322", 7062: "323",
    7063: "324", 7064: "713", 7065: "714", 7066: "715", 7067: "720",
    7068: "721", 7069: "722",
}
# Diamond-priced golden variants present in the tank-card catalog.
GOLDEN_TANK_CARDS = {7016, 7018, 7019, 7021, 7030, 7046, 7052}
# Typical same-tier golden price, with the adjacent bracket for tiers without one.
TANK_CARD_FALLBACK_DIAMONDS = (0, 5000, 5000, 5000, 15000, 15000, 15000, 45000)
TASK_LIMITED_TANK_ITEMS = {
    11004: "136", 11005: "137", 11006: "138", 11007: "139", 11008: "140",
    11010: "142", 11011: "143", 11012: "144", 11014: "146", 11016: "148",
}
TASK_BOX_CHOICES = {
    9009: tuple(TASK_LIMITED_TANK_ITEMS),
    9012: (9036, 9037, 9038),
    9036: (7019, 7023, 7030, 7032, 7033, 7034, 7045),
    9037: (7017, 7021, 7022, 7036, 7037, 7038, 7052),
    9038: (7020, 7024, 7025, 7031, 7040, 7041, 7042),
    9040: tuple(range(6501, 6509)),
    9043: tuple(SHOP_CREW),
}

SHOP_TIMEZONE = timezone(timedelta(hours=8))
# 2026-12-01 13:22：官方商城按每天早上 5 点换天，不是零点。
SHOP_RESET_HOUR = 5
RENAME_PRICE = 100
# TankRankName (00044). Offline cumulative curve interpolated over 99 promotions.
RANK_TITLES = ('三等兵', '二等兵', '一等兵', '下士', '中士', '上士', '军士长', '二级准尉', '一级准尉', '少尉', '中尉', '上尉', '少校', '中校', '上校', '准将', '少将', '中将', '上将', '特级上将')
RANK_ANCHORS = (0,100,500,1500,3700,7100,12300,20000,29000,41000,57000,76000,
                98000,125000,156000,192000,233000,280000,332000,390000,455000,
                527000,606000,692000,787000,889000,1000000,1122000,1255000,1400000)
def rank_threshold(step):
    i, r = divmod(step * (len(RANK_ANCHORS)-1), 99)
    if not r:
        return RANK_ANCHORS[i]
    return RANK_ANCHORS[i] + ((RANK_ANCHORS[i+1]-RANK_ANCHORS[i])*r + 49)//99

RANK_XP = tuple(map(rank_threshold, range(100)))
# TankVIPData (00053) stops at V5. Hold that rate for later tiers.
RANK_VIP_PERCENT = (0,40,60,80,100,120)

def military_rank(total):
    from bisect import bisect_right
    total = max(0, min(total, RANK_XP[-1]))
    level = bisect_right(RANK_XP, total)
    title = f"{(level-1)%5+1}星{RANK_TITLES[(level-1)//5]}"
    # The report subtracts the match gain from Exp to animate its slider.
    return level, total, RANK_XP[min(level,99)], title

def battle_base_experience(events, battle):
    base = (150 + 100*int(bool(events["wins"])) + 100*int(bool(battle["mvp"]))
            + 40*min(8, max(0,events["kills"])) + min(400,max(0,events["damage"])//250))
    if battle.get("encounter"):
        base *= 5
    return base


def rank_gain(events, battle, vip, total):
    base = battle_base_experience(events, battle)
    bonus = base * RANK_VIP_PERCENT[min(vip,5)] // 100
    room = max(0, RANK_XP[-1] - total)
    return min(room,base), min(max(0,room-base),bonus)

# Cumulative nominal diamonds from the offline recharge tiers.
VIP_THRESHOLDS = (0, 60, 300, 500, 1000, 2000, 5000, 10000, 30000, 60000,
                  100000, 200000, 300000, 400000)
# Gold, VIP cannon boxes, free revives, target ammo ID and ammo count.
VIP_BENEFITS = (
    (0, 0, 0, 0, 0),
    (200, 0, 1, 8021, 1), (600, 0, 2, 8021, 2), (1000, 0, 3, 8021, 3),
    (1500, 0, 4, 8021, 3), (2000, 0, 5, 8022, 1), (2500, 0, 6, 8022, 1),
    (3000, 0, 7, 8022, 2), (3500, 1, 10, 8022, 3), (4000, 2, 20, 8023, 1),
    (4500, 3, 500, 8023, 1), (5000, 4, 500, 8023, 2), (6000, 5, 500, 8023, 2),
    (7000, 6, 500, 8023, 3),  # Offline VIP13 tier.
)
VIP_TARGET_NAMES = {8021: "普通", 8022: "黄金", 8023: "钻石"}
VIP_RESET_HOUR = 6
VIP_CANNON_BOX = 9017
# M, D and S research-tree vehicles visible in the game's tier 1–7 roster.
ENCOUNTER_RESEARCH_IDS = (
    *range(1, 8), *range(11, 17), *range(20, 24), 115,
    *range(39, 46), *range(49, 55), *range(58, 62), 116,
    *range(77, 84), *range(87, 93), *range(96, 100), 117,
)
ENCOUNTER_TEAM_SIZE = 7
ENCOUNTER_PRICES = (50, 100, 150, 200)
ENCOUNTER_SWEEP_COINS = 14040
ENCOUNTER_SWEEP_EXP = battle_base_experience({"wins": 0, "kills": 0, "damage": 0},
                                             {"encounter": True, "mvp": False})
ENCOUNTER_SPEEDS = (25, 23, 20)
ENCOUNTER_SPAWN_SPACING = 11
ENCOUNTER_RETREAT_RANGE = 1.25
PRACTICE_RESPAWN_SECONDS = 10
PRACTICE_RESPAWN_PROTECTION = 5
PRACTICE_INVINCIBLE_BUFF = 33

# The client supplies the 14-slot board and animation. These pools and prices
# are local defaults because the original server's roulette table is unavailable.
ROULETTE_POOLS = (
    ((1101, 1), (1102, 1), (2000, 1), (2050, 1), (1101, 2), (1102, 2), (2000, 2),
     (2050, 2), (1101, 3), (1102, 3), (2050, 3), (1050, 1), (8021, 1), (8022, 1)),
    ((1101, 4), (1102, 4), (2000, 4), (2050, 4), (1050, 2), (1101, 6), (1102, 6),
     (2050, 6), (1050, 3), (2000, 6), (8022, 1), (8023, 1), (9013, 1), (1050, 5)),
    ((1101, 8), (1102, 8), (2000, 8), (2050, 8), (1050, 4), (1101, 10), (1102, 10),
     (2050, 10), (1050, 6), (2000, 10), (8023, 1), (9013, 1), (9013, 2), (1050, 8)),
)
ROULETTE_REFRESH_PRICES = (500, 10, 0)
ROULETTE_TICKETS = (8021, 8022, 8023)
ROULETTE_TICKET_NAMES = ("普通打靶弹", "黄金打靶弹", "钻石打靶弹")
ROULETTE_DAILY_LIMIT = 100
FUEL_RECOVERY_CAP = 6
FUEL_RECOVERY_SECONDS = 40 * 60
FUEL_PRICE = 100
FUEL_PURCHASE_AMOUNT = 6
FUEL_PURCHASE_LIMIT = 3
FREE_FUEL_ACTIVITY = 3
FREE_FUEL_AMOUNT = 6
FREE_FUEL_WINDOWS = ((12, 14), (20, 22))
TASK_RESET_HOUR = 6
# Each row contains the task ID, title, event, threshold and (item, count) rewards.
# Daily thresholds and amounts come from the archived player guide.
DAILY_TASKS = (
    (3001, "招募乘员", "recruit", 1, ((1, 492), (3, 340))),
    (3002, "提升科技", "technology", 1, ((1, 903), (3, 624))),
    (3003, "参与战斗", "battles", 3, ((1, 624), (3, 431))),
    (3004, "赢得胜利", "wins", 2, ((1, 689), (3, 476))),
    (3005, "击败敌人", "kills", 6, ((1, 738), (3, 510))),
    (3006, "每日五胜", "wins", 5, ((MEDAL_BOX, DAILY_MEDAL_BOXES),)),
)
# Legacy task IDs retained for old-save experience migration.
LEGACY_MAIN_TASKS = (
    (1001, "初出茅庐", "battles", 1, ((1, 1000), (3, 500))),
    (1002, "小试身手", "kills", 1, ((1, 1200), (3, 600))),
    (1003, "只为一胜", "wins", 1, ((1, 1500), (3, 750))),
    (1004, "战场英姿", "round_kills", 1, ((1, 1600), (3, 800))),
    (1005, "初出茅庐 II", "battles", 3, ((1, 2000), (3, 1000))),
    (1006, "小试身手 II", "kills", 5, ((1, 2200), (3, 1100))),
    (1007, "只为一胜 II", "wins", 3, ((1, 2500), (3, 1250))),
    (1008, "战场英姿 II", "kill_rounds", 3, ((1, 2800), (3, 1400))),
    (1009, "久经战阵", "battles", 10, ((1, 4000), (3, 2000))),
    (1010, "火力先锋", "kills", 10, ((1, 4500), (3, 2250))),
    (1011, "连战连捷", "wins", 10, ((1, 5000), (3, 2500))),
    (1012, "百炼成钢", "battles", 20, ((1, 6000), (3, 3000))),
)
LEGACY_BRANCH_TASKS = (
    (2001, "招兵买马", "recruit", 3, ((1, 1500), (3, 750))),
    (2002, "技术改良", "technology", 3, ((1, 1800), (5, 150))),
    (2003, "空投补给", "drops", 1, ((1, 2000), (5, 200))),
    (2004, "火力支援", "damage", 10000, ((1, 2500), (5, 300))),
    (2005, "战场补给员", "drops", 5, ((1, 3000), (5, 400))),
    (2006, "技术骨干", "technology", 10, ((1, 3500), (5, 500))),
    (2007, "装甲攻坚", "damage", 50000, ((1, 4000), (5, 600))),
)
# Main and branch task data from the supplied player archive.
MAIN_TASKS = (
    (1, "初出茅庐", "battles", 1, ((1, 1000), (3, 500))),
    (2, "战场新兵", "battles", 2, ((1, 1040), (3, 550))),
    (3, "小试身手", "kills", 1, ((1, 1081), (3, 605))),
    (4, "再展雄风", "kills", 2, ((1, 1124), (3, 665))),
    (5, "只为一胜", "wins", 1, ((1, 1168), (3, 731))),
    (6, "乘胜追击", "wins", 2, ((1, 1214), (3, 804))),
    (7, "战场英姿", "round_kills", 1, ((1, 1262), (3, 884))),
    (8, "威震沙场", "round_kills", 2, ((1, 1312), (3, 972))),
    (9, "战火震天", "battles", 3, ((1, 1364), (3, 1069))),
    (10, "果断出击", "kills", 3, ((1, 1418), (3, 1175))),
    (11, "捷报频传1", "wins", 2, ((1, 1474), (3, 1292))),
    (12, "钢铁巨兽", "round_kills", 2, ((1, 1532), (3, 1421))),
    (13, "醉卧沙场", "battles", 4, ((1, 1593), (3, 1563))),
    (14, "浴血奋战1", "kills", 4, ((1, 1656), (3, 1719))),
    (15, "捷报频传2", "wins", 2, ((1, 1722), (3, 1890))),
    (16, "名将风采1", "recruit", 1, ((1, 1790), (3, 2079))),
    (17, "战场争锋1", "round_kills", 2, ((1, 1861), (3, 2286))),
    (18, "熟练战阵1", "battles", 5, ((1, 1935), (3, 2514))),
    (19, "浴血奋战2", "kills", 5, ((1, 2012), (3, 2765))),
    (20, "捷报频传3", "wins", 3, ((1, 2092), (3, 3041))),
    (21, "名将风采2", "recruit", 1, ((1, 2175), (5, 300))),
    (22, "战场争锋2", "round_kills", 2, ((1, 2262), (5, 330))),
    (23, "熟练战阵2", "battles", 6, ((1, 2352), (5, 363))),
    (24, "浴血奋战3", "kills", 6, ((1, 2446), (5, 399))),
    (25, "捷报频传4", "wins", 3, ((1, 2543), (5, 438))),
    (26, "名将风采3", "recruit", 1, ((1, 2644), (5, 481))),
    (27, "战场争锋3", "round_kills", 3, ((1, 2749), (5, 529))),
    (28, "卫冕冠军1", "mvp", 1, ((1, 2858), (5, 581))),
    (29, "熟练战阵3", "battles", 7, ((1, 2972), (5, 639))),
    (30, "浴血奋战4", "kills", 7, ((1, 3090), (5, 702))),
    (31, "捷报频传5", "wins", 3, ((1, 3213), (5, 772))),
    (32, "名将风采4", "recruit", 2, ((1, 3341), (5, 849))),
    (33, "战场争锋4", "round_kills", 3, ((1, 3474), (5, 933))),
    (34, "卫冕冠军2", "mvp", 1, ((1, 3612), (5, 1026))),
    (35, "熟练战阵4", "battles", 8, ((1, 3756), (5, 1128))),
    (36, "浴血奋战5", "kills", 8, ((1, 3906), (5, 1240))),
    (37, "捷报频传6", "wins", 4, ((1, 4062), (5, 1364))),
    (38, "名将风采5", "recruit", 2, ((1, 4224), (5, 1500))),
    (39, "卫冕冠军3", "mvp", 2, ((1, 4392), (5, 1650))),
    (40, "战场争锋5", "round_kills", 3, ((1, 4567), (5, 1815))),
    (41, "熟练战阵5", "battles", 10, ((1, 4749), (9013, 1))),
    (42, "浴血奋战6", "kills", 15, ((1, 4938), (9013, 1))),
    (43, "捷报频传7", "wins", 5, ((1, 5135), (9013, 1))),
    (44, "卫冕冠军4", "mvp", 2, ((1, 5340), (9013, 2))),
    (45, "战场争锋6", "round_kills", 4, ((1, 5553), (9013, 2))),
    (46, "熟练战阵6", "battles", 12, ((1, 5775), (9013, 2))),
    (47, "浴血奋战7", "kills", 20, ((1, 6006), (9013, 3))),
    (48, "捷报频传8", "wins", 7, ((1, 6246), (9013, 3))),
    (49, "卫冕冠军5", "mvp", 3, ((1, 6495), (9013, 3))),
    (50, "战场争锋7", "round_kills", 4, ((1, 6754), (9023, 3))),
    (51, "熟练战阵7", "battles", 14, ((1, 7024), (9023, 3))),
    (52, "浴血奋战8", "kills", 30, ((1, 7304), (9023, 3))),
    (53, "捷报频传9", "wins", 8, ((1, 7596), (9023, 6))),
    (54, "卫冕冠军6", "mvp", 3, ((1, 7899), (9023, 6))),
    (55, "战场争锋8", "round_kills", 5, ((1, 8214), (9023, 6))),
    (56, "熟练战阵8", "battles", 17, ((1, 8542), (9023, 9))),
    (57, "浴血奋战9", "kills", 40, ((1, 8883), (9023, 9))),
    (58, "捷报频传10", "wins", 9, ((1, 9238), (9023, 9))),
    (59, "卫冕冠军7", "mvp", 3, ((1, 9607), (9013, 4))),
    (60, "战场争锋9", "round_kills", 6, ((1, 9991), (9013, 4))),
    (61, "熟练战阵9", "battles", 20, ((1, 10390), (9013, 5))),
    (62, "浴血奋战10", "kills", 50, ((1, 10805), (9013, 5))),
    (63, "捷报频传11", "wins", 10, ((1, 11237), (9013, 6))),
    (64, "卫冕冠军8", "mvp", 4, ((1, 11686), (9013, 6))),
    (65, "战场争锋10", "round_kills", 7, ((1, 12153), (9023, 12))),
    (66, "熟练战阵10", "battles", 30, ((1, 12639), (9023, 12))),
    (67, "浴血奋战11", "kills", 60, ((1, 13144), (9023, 15))),
    (68, "捷报频传12", "wins", 15, ((1, 13669), (9023, 15))),
    (69, "卫冕冠军9", "mvp", 5, ((1, 14215), (9023, 18))),
    (70, "战场争锋11", "round_kills", 8, ((1, 14783), (9023, 18))),
    (71, "熟练战阵11", "battles", 40, ((1, 15374), (9010, 1))),
    (72, "浴血奋战12", "kills", 80, ((1, 15988), (9010, 1))),
    (73, "捷报频传13", "wins", 20, ((1, 16627), (9010, 1))),
    (74, "卫冕冠军10", "mvp", 6, ((1, 17292), (9010, 1))),
    (75, "战场争锋12", "round_kills", 9, ((1, 17983), (6007, 2))),
    (76, "熟练战阵12", "battles", 60, ((1, 18702), (6007, 2))),
    (77, "浴血奋战13", "kills", 120, ((1, 19450), (6007, 2))),
    (78, "捷报频传14", "wins", 30, ((1, 20228), (6007, 2))),
    (79, "卫冕冠军11", "mvp", 7, ((1, 21037), (9010, 2))),
    (80, "战场争锋13", "round_kills", 10, ((1, 21878), (9010, 2))),
    (81, "熟练战阵13", "battles", 80, ((1, 22753), (9010, 2))),
    (82, "浴血奋战14", "kills", 160, ((1, 23663), (9010, 2))),
    (83, "捷报频传15", "wins", 40, ((1, 24609), (9045, 1))),
    (84, "卫冕冠军12", "mvp", 8, ((1, 25593), (9045, 1))),
    (85, "战场争锋14", "round_kills", 11, ((1, 26616), (9045, 1))),
    (86, "熟练战阵14", "battles", 100, ((1, 27680), (9045, 1))),
    (87, "浴血奋战15", "kills", 200, ((1, 28787), (6018, 1))),
    (88, "捷报频传16", "wins", 50, ((1, 29938), (6003, 1))),
    (89, "卫冕冠军13", "mvp", 10, ((1, 31135), (6016, 1))),
    (90, "战场争锋15", "round_kills", 12, ((1, 32380), (7015, 1))),
    (91, "熟练战阵15", "battles", 130, ((1, 33675), (6018, 1))),
    (92, "浴血奋战16", "kills", 260, ((1, 35022), (6003, 1))),
    (93, "捷报频传17", "wins", 65, ((1, 36422), (6016, 1))),
    (94, "卫冕冠军14", "mvp", 13, ((1, 37878), (7016, 1))),
    (95, "战场争锋16", "round_kills", 13, ((1, 39393), (6018, 2))),
    (96, "熟练战阵16", "battles", 160, ((1, 40968), (6003, 2))),
    (97, "浴血奋战17", "kills", 320, ((1, 42606), (6016, 2))),
    (98, "捷报频传18", "wins", 80, ((1, 44310), (7018, 1))),
    (99, "卫冕冠军15", "mvp", 16, ((1, 46082), (6002, 1))),
    (100, "战场争锋17", "round_kills", 14, ((1, 47925), (6012, 1))),
    (101, "熟练战阵17", "battles", 200, ((1, 49842), (6009, 1))),
    (102, "浴血奋战18", "kills", 400, ((1, 51835), (7017, 1))),
    (103, "捷报频传19", "wins", 100, ((1, 53908), (6002, 1))),
    (104, "卫冕冠军16", "mvp", 20, ((1, 56064), (6012, 1))),
    (105, "战场争锋18", "round_kills", 15, ((1, 58306), (6009, 1))),
    (106, "熟练战阵18", "battles", 250, ((1, 60638), (7019, 1))),
    (107, "浴血奋战19", "kills", 500, ((1, 63063), (9045, 2))),
    (108, "捷报频传20", "wins", 125, ((1, 65585), (9045, 2))),
    (109, "卫冕冠军17", "mvp", 25, ((1, 68208), (9045, 2))),
    (110, "战场争锋19", "round_kills", 16, ((1, 70936), (9045, 2))),
    (111, "熟练战阵19", "battles", 300, ((1, 73773), (7021, 1))),
    (112, "浴血奋战20", "kills", 600, ((1, 76723), (9043, 1))),
    (113, "捷报频传21", "wins", 150, ((1, 79791), (9043, 1))),
    (114, "卫冕冠军18", "mvp", 30, ((1, 82982), (9043, 1))),
    (115, "战场争锋20", "round_kills", 17, ((1, 86301), (9043, 1))),
    (116, "熟练战阵20", "battles", 400, ((1, 89753), (7020, 1))),
    (117, "浴血奋战21", "kills", 800, ((1, 93343), (6010, 1))),
    (118, "捷报频传22", "wins", 200, ((1, 97076), (6036, 1))),
    (119, "卫冕冠军19", "mvp", 40, ((1, 100959), (6035, 1))),
    (120, "战场争锋21", "round_kills", 18, ((1, 104997), (7023, 1))),
    (121, "熟练战阵21", "battles", 600, ((1, 109196), (9045, 3))),
    (122, "浴血奋战22", "kills", 1200, ((1, 113563), (9045, 3))),
    (123, "捷报频传23", "wins", 300, ((1, 118105), (7022, 1))),
    (124, "卫冕冠军20", "mvp", 60, ((1, 122829), (9045, 3))),
    (125, "战场争锋22", "round_kills", 19, ((1, 127742), (9045, 3))),
    (126, "熟练战阵22", "battles", 800, ((1, 132851), (9045, 3))),
    (127, "浴血奋战23", "kills", 1600, ((1, 138165), (7025, 1))),
    (128, "捷报频传24", "wins", 400, ((1, 143691), (9040, 1))),
    (129, "卫冕冠军21", "mvp", 80, ((1, 149438), (6037, 1))),
    (130, "战场争锋23", "round_kills", 20, ((1, 155415), (6043, 1))),
)
BRANCH_TASKS = (
    (2101, "战与火的洗礼1", "battles", 1, ((1, 1000), (3, 400))),
    (2102, "战与火的洗礼2", "battles", 2, ((1, 1125), (3, 480))),
    (2103, "战与火的洗礼3", "battles", 3, ((1, 1265), (3, 576))),
    (2104, "战与火的洗礼4", "battles", 5, ((1, 1423), (3, 691))),
    (2105, "战与火的洗礼5", "battles", 10, ((1, 1600), (3, 829))),
    (2106, "战与火的洗礼6", "battles", 20, ((1, 1800), (5, 300))),
    (2107, "战与火的洗礼7", "battles", 30, ((1, 2025), (5, 360))),
    (2108, "战与火的洗礼8", "battles", 50, ((1, 2278), (5, 432))),
    (2109, "战与火的洗礼9", "battles", 70, ((1, 2562), (5, 518))),
    (2110, "战与火的洗礼10", "battles", 100, ((1, 2882), (5, 621))),
    (2111, "战与火的洗礼11", "battles", 150, ((1, 3242), (9013, 1))),
    (2112, "战与火的洗礼12", "battles", 200, ((1, 3647), (9013, 2))),
    (2113, "战与火的洗礼13", "battles", 300, ((1, 4102), (9023, 3))),
    (2114, "战与火的洗礼14", "battles", 400, ((1, 4614), (9023, 6))),
    (2115, "战与火的洗礼15", "battles", 500, ((1, 5190), (9013, 3))),
    (2116, "战与火的洗礼16", "battles", 600, ((1, 5838), (9013, 4))),
    (2117, "战与火的洗礼17", "battles", 800, ((1, 6567), (9023, 9))),
    (2118, "战与火的洗礼18", "battles", 1000, ((1, 7387), (9023, 12))),
    (2119, "战与火的洗礼19", "battles", 1500, ((1, 8310), (9011, 4))),
    (2120, "战与火的洗礼20", "battles", 2000, ((1, 9348), (9009, 1))),
    (2121, "战与火的洗礼21", "battles", 2200, ((1, 10516), (9010, 1))),
    (2122, "战与火的洗礼22", "battles", 2500, ((1, 11830), (9025, 1))),
    (2123, "战与火的洗礼23", "battles", 2700, ((1, 13308), (9045, 1))),
    (2124, "战与火的洗礼24", "battles", 3000, ((1, 14971), (9012, 1))),
    (2125, "战与火的洗礼25", "battles", 3500, ((1, 16842), (9043, 1))),
    (2126, "战与火的洗礼26", "battles", 4000, ((1, 18947), (9043, 1))),
    (2127, "为胜利而战1", "wins", 1, ((1, 1000), (3, 400))),
    (2128, "为胜利而战2", "wins", 2, ((1, 1125), (3, 480))),
    (2129, "为胜利而战3", "wins", 3, ((1, 1265), (3, 576))),
    (2130, "为胜利而战4", "wins", 4, ((1, 1423), (3, 691))),
    (2131, "为胜利而战5", "wins", 5, ((1, 1600), (3, 829))),
    (2132, "为胜利而战6", "wins", 10, ((1, 1800), (5, 300))),
    (2133, "为胜利而战7", "wins", 15, ((1, 2025), (5, 360))),
    (2134, "为胜利而战8", "wins", 25, ((1, 2278), (5, 432))),
    (2135, "为胜利而战9", "wins", 35, ((1, 2562), (5, 518))),
    (2136, "为胜利而战10", "wins", 50, ((1, 2882), (5, 621))),
    (2137, "为胜利而战11", "wins", 75, ((1, 3242), (9013, 1))),
    (2138, "为胜利而战12", "wins", 100, ((1, 3647), (9013, 2))),
    (2139, "为胜利而战13", "wins", 150, ((1, 4102), (9023, 3))),
    (2140, "为胜利而战14", "wins", 200, ((1, 4614), (9023, 6))),
    (2141, "为胜利而战15", "wins", 250, ((1, 5190), (9013, 3))),
    (2142, "为胜利而战16", "wins", 300, ((1, 5838), (9013, 4))),
    (2143, "为胜利而战17", "wins", 400, ((1, 6567), (9023, 9))),
    (2144, "为胜利而战18", "wins", 500, ((1, 7387), (9023, 12))),
    (2145, "为胜利而战19", "wins", 750, ((1, 8310), (9011, 4))),
    (2146, "为胜利而战20", "wins", 1000, ((1, 9348), (9009, 1))),
    (2147, "为胜利而战21", "wins", 1100, ((1, 10516), (9010, 1))),
    (2148, "为胜利而战22", "wins", 1250, ((1, 11830), (9025, 1))),
    (2149, "为胜利而战23", "wins", 1350, ((1, 13308), (9045, 1))),
    (2150, "为胜利而战24", "wins", 1500, ((1, 14971), (9012, 1))),
    (2151, "为胜利而战25", "wins", 1750, ((1, 16842), (9043, 1))),
    (2152, "为胜利而战26", "wins", 2000, ((1, 18947), (9043, 1))),
    (2153, "战场收割机1", "round_kills", 1, ((1, 1000), (3, 400))),
    (2154, "战场收割机2", "round_kills", 2, ((1, 1125), (3, 480))),
    (2155, "战场收割机3", "round_kills", 3, ((1, 1265), (3, 576))),
    (2156, "战场收割机4", "round_kills", 4, ((1, 1423), (3, 691))),
    (2157, "战场收割机5", "round_kills", 5, ((1, 1600), (3, 829))),
    (2158, "战场收割机6", "round_kills", 6, ((1, 1800), (3, 994))),
    (2159, "战场收割机7", "round_kills", 7, ((1, 2025), (3, 1192))),
    (2160, "战场收割机8", "round_kills", 8, ((1, 2278), (5, 300))),
    (2161, "战场收割机9", "round_kills", 9, ((1, 2562), (5, 360))),
    (2162, "战场收割机10", "round_kills", 10, ((1, 2882), (5, 432))),
    (2163, "战场收割机11", "round_kills", 12, ((1, 3242), (5, 518))),
    (2164, "战场收割机12", "round_kills", 14, ((1, 3647), (5, 621))),
    (2165, "战场收割机13", "round_kills", 16, ((1, 4102), (5, 745))),
    (2166, "战场收割机14", "round_kills", 18, ((1, 4614), (5, 894))),
    (2167, "战场收割机15", "round_kills", 20, ((1, 5190), (9013, 1))),
    (2168, "战场收割机16", "round_kills", 23, ((1, 5838), (9013, 2))),
    (2169, "战场收割机17", "round_kills", 26, ((1, 6567), (9023, 3))),
    (2170, "战场收割机18", "round_kills", 29, ((1, 7387), (9023, 6))),
    (2171, "战场收割机19", "round_kills", 32, ((1, 8310), (9013, 3))),
    (2172, "战场收割机20", "round_kills", 36, ((1, 9348), (9013, 4))),
    (2173, "战场收割机21", "round_kills", 40, ((1, 10516), (9013, 5))),
    (2174, "战场收割机22", "round_kills", 45, ((1, 11830), (9023, 9))),
    (2175, "战场收割机23", "round_kills", 50, ((1, 13308), (9023, 12))),
    (2176, "战场收割机24", "round_kills", 55, ((1, 14971), (9023, 15))),
    (2177, "战场收割机25", "round_kills", 60, ((1, 16842), (9011, 4))),
    (2178, "战场收割机26", "round_kills", 65, ((1, 18947), (9009, 1))),
    (2179, "战场收割机27", "round_kills", 70, ((1, 21315), (9010, 1))),
    (2180, "战场收割机28", "round_kills", 75, ((1, 23979), (9025, 1))),
    (2181, "战场收割机29", "round_kills", 80, ((1, 26976), (9045, 1))),
    (2182, "战场收割机30", "round_kills", 85, ((1, 30348), (9012, 1))),
    (2183, "战场收割机31", "round_kills", 90, ((1, 34141), (9043, 1))),
    (2184, "战场收割机32", "round_kills", 95, ((1, 38408), (6010, 1))),
    (2185, "战场收割机33", "round_kills", 100, ((1, 43209), (9040, 1))),
    (2186, "钢铁英姿1", "kills", 1, ((1, 1000), (3, 400))),
    (2187, "钢铁英姿2", "kills", 2, ((1, 1125), (3, 480))),
    (2188, "钢铁英姿3", "kills", 3, ((1, 1265), (3, 576))),
    (2189, "钢铁英姿4", "kills", 6, ((1, 1423), (3, 691))),
    (2190, "钢铁英姿5", "kills", 8, ((1, 1600), (3, 829))),
    (2191, "钢铁英姿6", "kills", 10, ((1, 1800), (3, 994))),
    (2192, "钢铁英姿7", "kills", 15, ((1, 2025), (3, 1192))),
    (2193, "钢铁英姿8", "kills", 20, ((1, 2278), (3, 1430))),
    (2194, "钢铁英姿9", "kills", 30, ((1, 2562), (3, 1716))),
    (2195, "钢铁英姿10", "kills", 40, ((1, 2882), (3, 2059))),
    (2196, "钢铁英姿11", "kills", 50, ((1, 3242), (5, 300))),
    (2197, "钢铁英姿12", "kills", 70, ((1, 3647), (5, 360))),
    (2198, "钢铁英姿13", "kills", 100, ((1, 4102), (5, 432))),
    (2199, "钢铁英姿14", "kills", 150, ((1, 4614), (5, 518))),
    (2200, "钢铁英姿15", "kills", 200, ((1, 5190), (5, 621))),
    (2201, "钢铁英姿16", "kills", 250, ((1, 5838), (5, 745))),
    (2202, "钢铁英姿17", "kills", 300, ((1, 6567), (5, 894))),
    (2203, "钢铁英姿18", "kills", 400, ((1, 7387), (5, 1072))),
    (2204, "钢铁英姿19", "kills", 500, ((1, 8310), (5, 1290))),
    (2205, "钢铁英姿20", "kills", 600, ((1, 9348), (5, 1543))),
    (2206, "钢铁英姿21", "kills", 700, ((1, 10516), (9013, 1))),
    (2207, "钢铁英姿22", "kills", 800, ((1, 11830), (9013, 2))),
    (2208, "钢铁英姿23", "kills", 1000, ((1, 13308), (9023, 3))),
    (2209, "钢铁英姿24", "kills", 1200, ((1, 14971), (9023, 6))),
    (2210, "钢铁英姿25", "kills", 1400, ((1, 16842), (9013, 3))),
    (2211, "钢铁英姿26", "kills", 1700, ((1, 18947), (9013, 4))),
    (2212, "钢铁英姿27", "kills", 2000, ((1, 21315), (9013, 5))),
    (2213, "钢铁英姿28", "kills", 2500, ((1, 23979), (9023, 9))),
    (2214, "钢铁英姿29", "kills", 3000, ((1, 26976), (9023, 12))),
    (2215, "钢铁英姿30", "kills", 3500, ((1, 30348), (9023, 15))),
    (2216, "钢铁英姿31", "kills", 4000, ((1, 34141), (9011, 4))),
    (2217, "钢铁英姿32", "kills", 5000, ((1, 38408), (9011, 5))),
    (2218, "钢铁英姿33", "kills", 6000, ((1, 43209), (9009, 1))),
    (2219, "钢铁英姿34", "kills", 7000, ((1, 48610), (9010, 1))),
    (2220, "钢铁英姿35", "kills", 8000, ((1, 54686), (9025, 1))),
    (2221, "钢铁英姿36", "kills", 9000, ((1, 61521), (9045, 1))),
    (2222, "钢铁英姿37", "kills", 10000, ((1, 69211), (9012, 1))),
    (2223, "钢铁英姿38", "kills", 11000, ((1, 77862), (9043, 1))),
    (2224, "钢铁英姿39", "kills", 12000, ((1, 87594), (9043, 1))),
    (2225, "钢铁英姿40", "kills", 13000, ((1, 98543), (6011, 1))),
    (2226, "千军易得一将难求1", "recruit", 1, ((1, 1000), (3, 400))),
    (2227, "千军易得一将难求2", "recruit", 2, ((1, 1125), (3, 480))),
    (2228, "千军易得一将难求3", "recruit", 3, ((1, 1265), (3, 576))),
    (2229, "千军易得一将难求4", "recruit", 4, ((1, 1423), (3, 691))),
    (2230, "千军易得一将难求5", "recruit", 5, ((1, 1600), (3, 829))),
    (2231, "千军易得一将难求6", "recruit", 7, ((1, 1800), (5, 300))),
    (2232, "千军易得一将难求7", "recruit", 9, ((1, 2025), (5, 360))),
    (2233, "千军易得一将难求8", "recruit", 12, ((1, 2278), (5, 432))),
    (2234, "千军易得一将难求9", "recruit", 15, ((1, 2562), (5, 518))),
    (2235, "千军易得一将难求10", "recruit", 18, ((1, 2882), (5, 621))),
    (2236, "千军易得一将难求11", "recruit", 21, ((1, 3242), (9013, 1))),
    (2237, "千军易得一将难求12", "recruit", 25, ((1, 3647), (9013, 2))),
    (2238, "千军易得一将难求13", "recruit", 30, ((1, 4102), (9023, 3))),
    (2239, "千军易得一将难求14", "recruit", 40, ((1, 4614), (9023, 6))),
    (2240, "千军易得一将难求15", "recruit", 50, ((1, 5190), (9013, 3))),
    (2241, "千军易得一将难求16", "recruit", 60, ((1, 5838), (9013, 4))),
    (2242, "千军易得一将难求17", "recruit", 80, ((1, 6567), (9023, 9))),
    (2243, "千军易得一将难求18", "recruit", 100, ((1, 7387), (9023, 12))),
    (2244, "千军易得一将难求19", "recruit", 120, ((1, 8310), (9011, 4))),
    (2245, "千军易得一将难求20", "recruit", 150, ((1, 9348), (9009, 1))),
)
BLUEPRINT_BOX = 9011
CHALLENGE_TASKS = (
    (4001, "击败挑战 I", "kills", 1, ((1, 500), (8024, 5), (BLUEPRINT_BOX, 1))),
    (4002, "击败挑战 II", "kills", 2, ((1, 750), (8027, 5), (BLUEPRINT_BOX, 2))),
    (4003, "击败挑战 III", "kills", 3, ((1, 1000), (8030, 5), (BLUEPRINT_BOX, 3))),
    (4004, "击败挑战 IV", "kills", 4, ((1, 1250), (8026, 5), (BLUEPRINT_BOX, 4))),
    (4005, "击败挑战 V", "kills", 5, ((1, 1500), (8032, 5), (BLUEPRINT_BOX, 5))),
    (4011, "胜场挑战 I", "wins", 1, ((1, 500), (8024, 5))),
    (4012, "胜场挑战 II", "wins", 2, ((1, 750), (8025, 5))),
    (4013, "胜场挑战 III", "wins", 3, ((1, 1000), (8028, 5))),
    (4014, "胜场挑战 IV", "wins", 4, ((1, 1250), (8031, 5))),
    (4015, "胜场挑战 V", "wins", 5, ((1, 1500), (8029, 5))),
)
# The archived kill milestones are permanent in the offline edition.
BLUEPRINT_BOX_PRINTS = tuple(range(8008, 8021))
ACTIVITY_TASKS = (
    (5001, "新三坦图纸 I", "kills", 20, ((BLUEPRINT_BOX, 1),)),
    (5002, "新三坦图纸 II", "kills", 50, ((BLUEPRINT_BOX, 1),)),
    (5003, "新三坦图纸 III", "kills", 100, ((BLUEPRINT_BOX, 2),)),
    (5004, "新三坦图纸 IV", "kills", 200, ((BLUEPRINT_BOX, 2),)),
)
TASK_GROUPS = {11: MAIN_TASKS, 12: BRANCH_TASKS, 9: ACTIVITY_TASKS, 10: (), 6: DAILY_TASKS, 7: CHALLENGE_TASKS}
TASK_DESCRIPTIONS = {
    "recruit": "招募乘员 {0} 次",
    "technology": "升级科技 {0} 次",
    "battles": "完成 {0} 场战斗",
    "wins": "赢得 {0} 场战斗",
    "kills": "累计击败 {0} 辆敌方坦克",
    "round_kills": "单场击败 {0} 辆敌方坦克",
    "mvp": "累计获得 {0} 次MVP",
    "kill_rounds": "完成 {0} 场至少击败一辆敌方坦克的战斗",
    "drops": "累计拾取 {0} 个战场空投",
    "damage": "累计对敌方造成 {0} 点伤害",
}
CREW_RECRUIT_PRICES = (20, 100, 900)
CREW_RECRUIT_LIMITS = (0, 10, 2)
CREW_FREE_DRAWS = (1, 0, 0)
CREW_WASH_DAILY_LIMIT = 10
CREW_RESET_HOUR = 6
CREW_LEVEL_CAP = 80
CREW_INNATE_SKILLS = {
    3407: 19, 3408: 20, 3409: 5, 3500: 21, 3501: 22,
    3503: 23, 3504: 24, 3505: 25, 3521: 26, 3522: 27,
    3523: 28, 3525: 29, 3527: 30, 3528: 31, 3529: 33,
    3530: 32, 3532: 34,
}
# 00041.bin: required level, duplicate count, medals, coins.
CREW_NAME_GROUP = {1401: 1, 1402: 2, 1403: 2, 1404: 3, 1405: 3, 1406: 1, 2401: 4, 2402: 5, 2403: 5, 2404: 6, 2405: 6, 2406: 4, 3401: 7, 3402: 8, 3403: 8, 3404: 9, 3405: 9, 3406: 7, 3407: 10, 3408: 11, 3409: 12, 3410: 7, 3500: 13, 3501: 14, 3503: 15, 3504: 16, 3505: 17, 3506: 2, 3507: 5, 3508: 9, 3509: 6, 3510: 4, 3511: 1, 3512: 3, 3513: 8, 3514: 7, 3515: 5, 3516: 2, 3517: 9, 3521: 18, 3522: 19, 3523: 20, 3524: 21, 3525: 22, 3526: 23, 3527: 24, 3528: 25, 3529: 26, 3530: 27, 3531: 29, 3532: 28}
CREW_ADVANCE = {
    **dict.fromkeys((1401, 1402, 1403, 1404, 1405, 1406, 2401, 2402, 2403, 2404, 2405, 2406, 3401, 3402, 3403, 3404, 3405, 3406, 3410, 3506, 3507, 3508, 3509, 3510, 3511, 3512, 3513, 3514, 3515, 3516, 3517, 3524, 3526),
                    ((15, 1, 50, 10000), (30, 2, 100, 20000), (45, 3, 200, 40000), (60, 3, 400, 80000))),
    **dict.fromkeys((3407, 3408, 3409, 3500, 3501, 3503, 3504, 3505, 3521, 3522, 3523, 3525, 3527, 3528, 3529, 3530, 3531, 3532),
                    ((15, 1, 100, 10000), (30, 2, 200, 20000), (45, 3, 400, 40000), (60, 3, 800, 80000))),
}

CREW_CAPACITY = 200
# 00036.bin column 43 (zero based), identical for all 457 records.
DURABILITY_MAX = 150
# Offline tuning, not data from the original server.
WEAR_PER_MATCH = 10
WEAR_PER_DEATH = 5
REPAIR_COINS_PER_TIER = 1
# Sky flags: 0 normal day, 3 winter day, 1 night (winter materials where available).
PRACTICE_SKIES_BY_MAP = {
    **dict.fromkeys((50, 52, 61, 64, 66, 72, 77, 83, 88, 99), (0, 3, 1)),
    73: (0, 1),  # Has night lighting; no alternate winter materials or snow effect.
}


def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def pb_uint(field, value):
    return varint((field << 3) | 0) + varint(value)


def pb_bytes(field, data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return varint((field << 3) | 2) + varint(len(data)) + data


def pb_float(field, value):
    """float 字段：wire type 5（32 位定长），小端。"""
    return varint((field << 3) | 5) + struct.pack("<f", value)


def frame(ptype, cmd, body=b""):
    return struct.pack("<H", 4 + len(body)) + bytes([ptype, cmd]) + body


# ── 25/1 里带的 TankID，以及它到模型号的映射（2026-11-29 第一轮）──────────
# 25/1 走 base+1（19101），52/111 APPEAR 走 base+2（19102），两条是不同的 Conn 实例，
# 所以 TankID 放在模块级共享，别挂到 self 上。
# Unity world (X, Y up, Z). This flat point is on scene052's Terrain04 collider.
# It is a local practice spawn. The original server's spawn table is unavailable.
# Estimated from the two markings on map 052's 250-by-250 minimap.
PRACTICE_SPAWNS_052 = ((207.0, 0.1, 196.0), (51.0, 0.1, 36.0))
PRACTICE_MAP_CENTER_052 = (125.0, 125.0)
# The chassis is rotated 180 degrees relative to the client root on spawn.
PRACTICE_SPAWN_ROOT_OFFSET = 180
# The supplied garage readout includes equipped bonuses, in front/side/rear order.
PRACTICE_VIEW_DISTANCE = 75
PRACTICE_PROXIMITY_SPOTTING = 50
PRACTICE_SIGHT_LOSS_DELAY = 0.65
PRACTICE_DAMAGE_DURATION = 5.0
ENGINE_FIRE_BUFF = 3
ENGINE_FIRE_EFFECT = 4
ENGINE_FIRE_SECONDS = 6.0
ENGINE_FIRE_PERCENT_PER_SECOND = 2
FIRE_EXTINGUISHER_ITEM = 2080
PRACTICE_TRACK_BREAK_DURATION = 6.0
PRACTICE_CREW_INJURY_CHANCE = 800
PRACTICE_RICOCHET_EFFECT = 1
# Arena attack effect IDs and TankFightBuff table IDs are separate.
PRACTICE_INJURY_BUFFS = {2: 1, 3: 2, 6: 4, 7: 5, 8: 6}
REFINED_FUEL_ITEM = 2000
REFINED_FUEL_BUFF = 7
REFINED_FUEL_SECONDS = 4
REFINED_FUEL_COOLDOWN = 10
REPAIR_KIT_ITEM = 2050
REPAIR_KIT_BUFF = 41
REPAIR_KIT_SECONDS = 5
REPAIR_KIT_COOLDOWN = 30
CAMO_NET_ITEM = 2040
CAMO_NET_BUFF = 10
CAMO_NET_SECONDS = 10
PRACTICE_TOOL_COOLDOWNS = {REFINED_FUEL_ITEM: REFINED_FUEL_COOLDOWN, REPAIR_KIT_ITEM: REPAIR_KIT_COOLDOWN,
                           CAMO_NET_ITEM: 60, FIRE_EXTINGUISHER_ITEM: 6, 2090: 30, 3000: 60}
PRACTICE_COUNTDOWN = 5
BIO_FREE_MOVEMENT_SECONDS = 10
BIO_BOT_COUNT = 5
BIO_UPGRADE_PRICES = (20, 50)
BIO_INFECTION_BUFFS = (2689, 2690, 2691)
BIO_CONTACT_SECONDS = 30
BIO_TARGET_PULSE_SECONDS = 0.18
BIO_INFECTION_STEPS = (1, 2, 3)
BIO_REACH = 16
BIO_AMMO = 9999
PRACTICE_PLAYER_ID = "1001"
PRACTICE_DROP_INDEX = 100
# Client IDs and buff durations from tables 00004/00048. Magnitudes are local tuning.
PRACTICE_DROPS = {
    1000: ("钻石", 0, {}),
    1001: ("加速燃油", 36, {18: 3000}),
    1002: ("减伤盾牌", 37, {"damage_taken": -2000}),
    1003: ("加攻炮弹", 38, {1: 2000}),
    1004: ("加血箱子", 39, {}),
}
# Leave the crate slightly suspended in scene 052. The client adds 0.5 to this height.
PRACTICE_DROP_PAIRS = (((92, 153), (166, 79)), ((96, 149), (162, 83)), ((100, 145), (158, 87)))
PRACTICE_AIR_FLY_MS = 6000
PRACTICE_DROP_FALL_MS = 2500
PRACTICE_PICKUP_RADIUS = 7
# scene052 (level3) qiquyu world transform and rendered mesh radius.
PRACTICE_CAPTURE_CENTER = (113.42, 139.56)
PRACTICE_CAPTURE_RADIUS = 10.30
PRACTICE_CAPTURE_SECONDS = 30
PRACTICE_CAPTURE_MIN_BATTLE_SECONDS = 4 * 60 + 30
ENCOUNTER_BATTLE_SECONDS = 5 * 60
PRACTICE_CAPTURE_RUSH_SECONDS = 120
FLAMETHROWER_FIRE_TYPE = 2
# Offline short-range setting. Property 40 is transmitted in hundredths of a map unit.
FLAMETHROWER_RANGE = 20
FIRE_TICK_TOLERANCE_MS = 25
SLOW_SHELL_ITEM = 1000
SILENCE_SHELL_ITEM = 1020
TURRET_LOCK_SHELL_ITEM = 1030
PRACTICE_AMMO_TYPES = frozenset((0, SLOW_SHELL_ITEM, 1010, 1020, 1030, 1040, 1050, 1100, 1101, 1102))
BOT_ITEM_PUBLIC_COOLDOWN = 2
BOT_ATTACK_ITEM_COOLDOWN = 10
BOT_ATTACK_ITEMS = (PRACTICE_AMMO_TYPES - {0}) | {3000}
COMMANDER_SKILL_COOLDOWN = 60
CREW_KILL_SKILLS = {5: "heal", 11: "speed", 17: "reload", 19: "heal", 22: "regen",
                    24: "speed", 32: "regen"}
CREW_HIT_SKILLS = {6: "guard", 12: "aim", 14: "accuracy", 18: "attack", 20: "attack",
                   21: "bounce", 25: "attack", 27: "aim", 29: "guard"}
CREW_MODIFIER = {"speed": 18, "reload": 2, "attack": 1, "guard": "damage_taken"}
COMMANDER_CATEGORIES = ("health", "defense", "offense", "offense", "precision", "mobility", "offense", "defense")
HEAVY_CLOSE_DISTANCE = 13
MEDIUM_FLANK_DISTANCE = 10
BOT_TARGET_MID_DISTANCE = 35
BOT_TARGET_DISTANCE_GAP = 8
BOT_TARGET_SWITCH_DELAY = 0.5
BOT_PURSUIT_WINDOW = 5.0
BOT_PURSUIT_DURATION = 5.0
BOT_SUPPORT_WINDOW = 14.0
BOT_FIRE_ALIGNMENT_SECONDS = 0.12
BOT_CLOSE_AIM_MEMORY = 0.5
# Routes through the outer lanes of map 052. Each entry joins its lane's patrol loop.
BOT_ENTRY_ROUTES_052 = (
    (((183, 213), (153, 218), (121, 212), (94, 186), (89, 166), (72, 145)),
     ((212, 176), (216, 155), (200, 134), (190, 118), (185, 119))),
    (((57, 63), (59, 94), (66, 112), (72, 145)),
     ((81, 32), (105, 30), (114, 51), (144, 59), (166, 92), (185, 119))),
)
BOT_PATROL_ROUTES_052 = (
    ((72, 145), (93, 165), (99, 146), (103, 116), (76, 112)),
    ((185, 119), (179, 142), (160, 155), (148, 131), (154, 110), (178, 102)),
)
# Milliseconds in the local item table are expressed as seconds here.
BOT_ITEM_COOLDOWNS = {1010: 30, 1020: 30, 1030: 10, 1040: 6, 1101: 10,
                      REFINED_FUEL_ITEM: REFINED_FUEL_COOLDOWN, 2040: 60, 2050: REPAIR_KIT_COOLDOWN, 2090: 30, 3000: 60}


def practice_spawn_yaw(position, width=250):
    x, _, z = position
    center_x = center_z = width / 2
    return math.degrees(math.atan2(center_x - x, center_z - z)) % 360


@lru_cache(maxsize=1)
def practice_crew_catalog():
    path = Path(__file__).with_name("practice-crew-skills.json")
    return json.loads(path.read_text(encoding="utf-8"))


def pb_read_varint(buf, i):
    """读一个 varint，返回 (值, 新下标)。"""
    shift = 0
    val = 0
    while i < len(buf):
        b = buf[i]
        i += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, i
        shift += 7
    raise ValueError("varint 截断")


def pb_field_bytes(frame_bytes, want, skip=4):
    """从整帧（4 字节长度头 + type + cmd + body）里取指定编号的 length-delimited 字段原文。

    只取字符串/内嵌消息这类 wire type 2 的字段；没有就返回 None。
    """
    i = skip
    n = len(frame_bytes)
    while i < n:
        key, i = pb_read_varint(frame_bytes, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            _, i = pb_read_varint(frame_bytes, i)
        elif wire == 2:
            ln, i = pb_read_varint(frame_bytes, i)
            if field == want:
                return frame_bytes[i:i + ln]
            i += ln
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        else:
            return None
    return None


def protobuf_fields(data):
    """Yield field number, wire type, value, and the unchanged encoding."""
    offset = 0
    while offset < len(data):
        start = offset
        key, offset = pb_read_varint(data, offset)
        number, wire = key >> 3, key & 7
        if number == 0:
            raise ValueError("invalid protobuf field number")
        if wire == 0:
            value, offset = pb_read_varint(data, offset)
        elif wire in (1, 2, 5):
            if wire == 2:
                size, offset = pb_read_varint(data, offset)
            else:
                size = 8 if wire == 1 else 4
            end = offset + size
            if end > len(data):
                raise ValueError("truncated protobuf field")
            value = data[offset:end]
            offset = end
        else:
            raise ValueError("unsupported protobuf wire type")
        yield number, wire, value, data[start:offset]


def required_field(data, number, wire):
    values = [value for key, kind, value, _ in protobuf_fields(data)
              if key == number and kind == wire]
    if len(values) != 1:
        raise ValueError(f"expected one field {number}")
    return values[0]


# 00036 columns 2,55,71,72 for unowned permanent offers. Price comes from 35/17.
SPECIAL_PURCHASE = {'65': (1, 1, 0, 0), '103': (1, 2, 0, 0), '118': (1, 2, 0, 0), '186': (2, 0, 0, 0), '193': (2, 0, 0, 0), '128': (2, 0, 0, 0), '196': (2, 0, 8042, 50), '197': (2, 0, 0, 0), '715': (2, 0, 0, 0), '716': (2, 0, 8041, 50), '723': (2, 0, 8040, 50), '724': (2, 0, 8043, 50), '725': (2, 0, 8044, 50), '726': (2, 0, 8045, 50), '108': (1, 7, 0, 0), '712': (1, 0, 0, 0)}

class DepotPartsState:
    """Persist local depot equipment, garage positions, and test balances."""

    # SlottedPrice rows 3 and 4 for T2 and KV1. Each entry is
    # (coins, diamonds, alloy), indexed by the current open slot count minus one.
    slot_prices = {
        "3": ((10, 0, 0), (0, 2, 2), (0, 60, 600)),
        "96": ((10, 0, 0), (0, 2, 2), (0, 180, 1800)),
    }
    # Visible, coin-only parts in TankParts for the two local test vehicles.
    part_prices = {
        "3": ((3, 133, 263, 393, 523, 653, 783, 913), 1890, (
            (3913, 286, 9000), (5990, 465, 8500), (8103, 657, 6000),
            (10242, 858, 4000), (12403, 1068, 2500))),
        "96": ((75, 205, 335, 465, 595, 725, 855, 985), 2360, (
            (4886, 343, 8000), (7480, 558, 7000), (10118, 788, 4000),
            (12789, 1030, 2500), (15487, 1282, 1500))),
    }

    def __init__(self, stages, path, catalog=None, supply_enabled=False):
        self.path = Path(path)
        stamp = self.path.with_name("created.txt")
        if not stamp.exists():
            stamp.write_text(datetime.now(SHOP_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S"))
        self.created = stamp.read_text()
        self.lock = threading.RLock()
        self.catalog = catalog
        self.crew_catalog = (catalog or {}).get("_crew")
        self.crew = None
        self.supply_enabled = supply_enabled
        self.claimed_supplies = set()
        self.supply_clients = set()
        self.shop_day = ""
        self.shop_bought = {}
        self.shop_items = {}
        self.warehouse_consumed = {}
        self.warehouse_catalog = (catalog or {}).get("_warehouse", {})
        # The exported limits omit the mine category. Item 3000 has an 8-unit slot in 00033.
        self.carry_limits = {"3000": 8, **(catalog or {}).get("_carry_limits", {})}
        self.warehouse = None
        self.battle_catalog = (catalog or {}).get("_battle", {})
        self.carried_pack = None
        self.carried_items = ()
        self.carried_spent = {}
        self.carried_slots = {}
        self.technology_catalog = (catalog or {}).get("_technology", {})
        self.technology = {}
        self.technology_changes = {}
        self.technology_cooldowns = {}
        self.paint_catalog = (catalog or {}).get("_paint", {})
        self.paint_owned = {}
        self.paint_equipped = {}
        self.evolution_catalog = (catalog or {}).get("_evolution", {})
        self.evolution_levels = {}
        self.research_exp = 0
        self.research_exp_deferred = False
        self.player_name = None
        self.vip_recharge = 0
        self.vip_daily = {}
        self.mailbox = {}
        self.roulette = {}
        self.fuel = {}
        self.tasks = {"task_rank_v1": True}
        self.map_rotation = {}
        self.encounter_attempts = {}
        self.durability = {}
        self.settings = [0, 0, 0, 0]
        self.fuel_admission = None
        self.parts = {}
        self.slots = {}
        self.carport_prices = {}
        self.owned_tanks = {}
        self.special_prices = {}
        self.purchased_tanks = set()
        self.reward_tank_expires = {}
        self.carports = 0
        self.parked = {}
        summoner = None
        diamonds = None
        for _, packet in stages:
            kind = tuple(packet[2:4])
            if kind == (35, 0):
                self.carports = required_field(packet[4:], 2, 0)
                self.owned_tanks = {
                    required_field(value, 1, 2).decode("utf-8"): str(required_field(value, 2, 0))
                    for field, wire, value, _ in protobuf_fields(packet[4:])
                    if (field, wire) == (1, 2)
                }
                self.evolution_levels = {
                    required_field(value, 1, 2).decode("utf-8"): required_field(value, 11, 0)
                    for field, wire, value, _ in protobuf_fields(packet[4:])
                    if (field, wire) == (1, 2)
                }
            elif kind == (35, 3):
                self.parked = {
                    required_field(value, 1, 0): required_field(value, 2, 2).decode("utf-8")
                    for field, wire, value, _ in protobuf_fields(packet[4:])
                    if (field, wire) == (1, 2)
                }
            elif kind == (35, 17):
                self.special_prices = {str(required_field(v,1,0)): required_field(v,2,0)
                                       for k,w,v,_ in protobuf_fields(packet[4:]) if (k,w)==(1,2)}
            elif kind == (35, 15):
                self.carport_prices = {
                    required_field(value, 1, 0): (required_field(value, 2, 0), required_field(value, 3, 0))
                    for field, wire, value, _ in protobuf_fields(packet[4:])
                    if (field, wire) == (1, 2)
                }
            elif kind == (35, 6) and self.technology_catalog:
                for field, wire, record, _ in protobuf_fields(packet[4:]):
                    if (field, wire) == (1, 2):
                        tech_id = required_field(record, 1, 0)
                        self.technology[tech_id] = (
                            required_field(record, 2, 0), required_field(record, 3, 0),
                        )
            elif kind == (35, 19):
                tank, part_id, part = self.decode_part_frame(packet)
                self.parts[tank, part_id] = part
            elif packet[2:4] == bytes((35, 20)):
                tank = required_field(packet[4:], 1, 2).decode("utf-8")
                self.slots[tank] = required_field(packet[4:], 2, 0)
            elif packet[2:4] == bytes((21, 100)):
                summoner = required_field(packet[4:], 1, 2)
                if not self.research_exp_deferred:
                    self.research_exp = required_field(summoner, 8, 0)
            elif kind == (21, 107):
                self.research_exp = required_field(packet[4:], 1, 0)
                self.research_exp_deferred = True
            elif packet[2:4] == bytes((38, 1)):
                diamonds = required_field(packet[4:], 1, 0)
            elif kind == (39, 0) and required_field(packet[4:], 1, 0) == 0:
                self.warehouse = packet
            elif kind == (39, 0) and required_field(packet[4:], 1, 0) == 1:
                self.carried_pack = packet
                self.carried_items = tuple(item for field, wire, item, _ in protobuf_fields(packet[4:])
                                           if (field, wire) == (2, 2))
            elif kind == (40, 0) and self.crew_catalog:
                self.crew = {
                    "members": dict(decode_crew_member(record) for field, wire, record, _
                                    in protobuf_fields(packet[4:]) if (field, wire) == (1, 2)),
                    "capacity": required_field(packet[4:], 2, 0), "next": 1,
                    "day": "", "draws": [0, 0, 0], "free": [0, 0, 0], "wash": {}, "wash_used": 0,
                }
        self.balances = None if summoner is None or diamonds is None else (
            required_field(summoner, 6, 0), diamonds, required_field(summoner, 24, 0)
        )
        self.medals = next((v for i,w,v,_ in protobuf_fields(summoner or b"") if (i,w)==(26,0)), 0)
        self.base_player_name = required_field(summoner, 3, 2).decode("utf-8") if summoner else None
        self.fuel = {"amount": FUEL_RECOVERY_CAP, "next": 0, "day": "", "bought": 0}
        self.flags = {key: bool(required_field(part, 3, 0))
                      for key, part in self.parts.items()}
        self.levels = {key: required_field(part, 4, 0) for key, part in self.parts.items()}
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.normalize_crew_roster()
            self.normalize_equipped_parts()
            return
        if not isinstance(saved, dict):
            raise ValueError("invalid parts save")
        economy = saved.pop("_economy", None)
        profile = saved.pop("_profile", {})
        self.medals = profile.get("medals", self.medals)
        self.player_name = profile.get("name")
        self.vip_recharge = profile.get("vip_recharge", 0)
        self.vip_daily = saved.pop("_vip_daily", {})
        self.mailbox = saved.pop("_mailbox", {})
        self.roulette = saved.pop("_roulette", {})
        self.fuel = saved.pop("_fuel", self.fuel)
        self.tasks = saved.pop("_tasks", {})
        if 1001 in self.tasks.get("claimed", []) and 1 not in self.tasks["claimed"]:
            self.tasks["claimed"].append(1)
        # Pre-fix saves granted research only. Reconstruct just the recorded claims
        # and auto-paid milestones of the last retained day, never older totals.
        owed = 0
        if not self.tasks.get("task_rank_v1"):
            claimed = set(self.tasks.get("claimed", []))
            today = self.tasks.get("today", {})
            owed = sum(dict(row[4]).get(3, 0) for row in LEGACY_MAIN_TASKS + LEGACY_BRANCH_TASKS + ACTIVITY_TASKS
                       if row[0] in claimed)
            owed += sum(dict(items).get(3, 0) for _, _, event, threshold, items in DAILY_TASKS
                        if today.get(event, 0) >= threshold)
            if owed:
                self.credit_task_rank(owed)
            self.tasks["task_rank_v1"] = True
        self.map_rotation = saved.pop("_map_rotation", {})
        self.encounter_attempts = saved.pop("_encounter_attempts", {})
        self.settings = saved.pop("_settings", self.settings)
        self.durability = saved.pop("_durability", {})
        if len(self.settings) != 4 or any(v not in (0, 1) for v in self.settings):
            raise ValueError("invalid settings")
        if any(not 0 <= v <= DURABILITY_MAX for v in self.durability.values()):
            raise ValueError("invalid durability")
        # Optional, single-use import only for the matching lifetime totals.
        history = self.path.with_name("profile-baseline.json")
        if "battle_extras" not in self.tasks and history.is_file():
            baseline = json.loads(history.read_text(encoding="utf-8"))
            if all(self.tasks.get("lifetime", {}).get(k) == v for k, v in baseline["match"].items()):
                self.tasks["battle_extras"] = baseline["extras"]
        stored_crew = saved.pop("_crew", None)
        if stored_crew is not None:
            self.crew = stored_crew
        self.normalize_crew_roster()
        shop = saved.pop("_gift_shop", {})
        self.shop_day = shop.get("day", "")
        self.shop_bought = shop.get("bought", {})
        self.shop_items = shop.get("items", {})
        self.warehouse_consumed = saved.pop("_warehouse_consumed", {})
        self.carried_spent = saved.pop("_carried_spent", {})
        self.carried_slots = saved.pop("_carried_slots", {})
        technology = saved.pop("_technology", {})
        self.technology_changes = technology.get("levels", {})
        self.technology_cooldowns = technology.get("cooldowns", {})
        paint = saved.pop("_paint", {})
        self.paint_owned = paint.get("owned", {})
        self.paint_equipped = paint.get("equipped", {})
        evolution = saved.pop("_evolution", {})
        self.research_exp = evolution.get("research_exp", self.research_exp)
        self.evolution_levels.update(evolution.get("levels", {}))
        levels = saved.pop("_part_levels", {})
        self.claimed_supplies = set(saved.pop("_offline_supply", []))
        if not self.claimed_supplies <= SUPPLY_TIERS.keys():
            raise ValueError("invalid offline supply save")
        self.reward_tank_expires = saved.pop("_reward_tank_expires", {})
        for tank in saved.pop("_purchased_tanks", []):
            if (tank not in SPECIAL_PURCHASE and tank not in TASK_TANK_ITEMS.values()
                    and tank not in TASK_LIMITED_TANK_ITEMS.values()):
                raise ValueError("invalid purchased vehicle")
            if tank not in self.owned_tanks.values():
                self.purchased_tanks.add(tank)
                self.owned_tanks[tank] = tank
                self.evolution_levels.setdefault(tank, 0)
        garage = saved.pop("_garage", None)
        if garage is not None and self.carport_prices:
            count = garage["capacity"]
            parked = {int(position): tank for position, tank in garage["parked"].items()}
            if (type(count) is not int or not self.carports <= count <= max(self.carport_prices) + 1
                    or set(parked) != set(range(len(parked))) or len(parked) > count
                    or len(set(parked.values())) != len(parked)
                    or not set(parked.values()) <= self.owned_tanks.keys()):
                raise ValueError("invalid saved garage")
            self.carports = count
            self.parked = parked
        if economy is not None and self.balances is not None:
            balances = economy["balances"]
            if (len(balances) != 3 or
                    any(type(value) is not int or not 0 <= value <= 2147483647 for value in balances)):
                raise ValueError("invalid saved balances")
            for tank, count in economy["slots"].items():
                base, prices = self.slot_rule(tank)
                if prices and self.open_slot_count(tank):
                    if type(count) is not int or not base <= count <= base + len(prices):
                        raise ValueError("invalid saved slot count")
                    self.slots[tank] = count
            self.balances = tuple(balances)
            for tank, tank_levels in levels.items():
                ids, _, costs = self.part_rule(tank)
                for part_id, level in tank_levels.items():
                    key = tank, int(part_id)
                    if key[1] not in ids or not self.open_slot_count(tank):
                        continue
                    if type(level) is not int or not 0 <= level <= len(costs):
                        raise ValueError("invalid saved part level")
                    self.parts.setdefault(key, self.new_part_record(key[1]))
                    self.flags.setdefault(key, False)
                    self.levels[key] = level
        for tank, flags in saved.items():
            if not isinstance(flags, dict):
                raise ValueError("invalid tank parts save")
            for part_id, equipped in flags.items():
                if type(equipped) is not bool:
                    raise ValueError("invalid equipment flag")
                key = tank, int(part_id)
                if key in self.flags:
                    self.flags[key] = equipped
        repaired_parts = self.normalize_equipped_parts()
        # Older shop purchases stored this currency as an unusable warehouse item.
        # Removing the old entry and adding the balance in the same save makes this idempotent.
        migrate_medals = self.shop_items.pop("7", 0)
        if migrate_medals:
            if not 0 <= self.medals + migrate_medals <= 2147483647:
                raise ValueError("进阶勋章超出余额上限")
            self.medals += migrate_medals
        expired = self.expire_reward_tanks()
        # Upgrade saves that already completed today's five wins.
        if (self.tasks.get("day") == self.task_day() and self.tasks.get("today", {}).get("wins", 0) >= 5
                and self.daily_boxes_due() > 0):
            self.grant_daily_medal_box()
            self.save()
        elif owed or expired or migrate_medals or repaired_parts:
            self.save()

    def expire_reward_tanks(self):
        now = int(time.time())
        expired = {tank for tank, expires in self.reward_tank_expires.items() if expires <= now}
        if not expired:
            return False
        for tank in expired:
            self.reward_tank_expires.pop(tank, None)
            self.purchased_tanks.discard(tank)
            self.owned_tanks.pop(tank, None)
            self.evolution_levels.pop(tank, None)
            self.slots.pop(tank, None)
            self.durability.pop(tank, None)
            self.paint_equipped.pop(tank, None)
        for key in list(self.parts):
            if key[0] in expired:
                self.parts.pop(key)
                self.flags.pop(key, None)
                self.levels.pop(key, None)
        self.parked = dict(enumerate(tank for _, tank in sorted(self.parked.items()) if tank not in expired))
        return True

    def daily_boxes_due(self):
        if self.tasks.get("medal_box_day") != self.tasks["day"]:
            return DAILY_MEDAL_BOXES
        # Alpha 08 recorded the day only and granted one box, even if already opened.
        return max(0, DAILY_MEDAL_BOXES - self.tasks.get("medal_box_count", 1))

    def grant_daily_medal_box(self):
        self.add_warehouse_item(MEDAL_BOX, self.daily_boxes_due())
        self.warehouse_frame()
        self.tasks = {**self.tasks, "medal_box_day": self.tasks["day"],
                      "medal_box_count": DAILY_MEDAL_BOXES}

    @staticmethod
    def decode_part_frame(packet):
        tank = required_field(packet[4:], 1, 2).decode("utf-8")
        part = required_field(packet[4:], 2, 2)
        return tank, required_field(part, 1, 0), part

    def part_rule(self, tank):
        if self.catalog is None:
            return self.part_prices.get(tank, ((), 0, ()))
        model = self.catalog.get(self.owned_tanks.get(tank))
        return model["parts"] if model is not None else ((), 0, ())

    def exclusive_part_groups(self, tank):
        ids, _, _ = self.part_rule(tank)
        if len(ids) != 8:
            return ()
        # Original TankPartsData.mLoc groups for the eight catalog entries.
        return tuple((ids[first], ids[second]) for first, second in ((0, 3), (1, 4), (2, 5), (6, 7)))

    def normalize_equipped_parts(self):
        changed = False
        for tank in {owner for (owner, _), equipped in self.flags.items() if equipped}:
            for group in self.exclusive_part_groups(tank):
                first, second = ((tank, part) for part in group)
                if self.flags.get(first) and self.flags.get(second):
                    remove = second if self.levels[first] >= self.levels[second] else first
                    self.flags[remove] = False
                    changed = True
        return changed

    def slot_rule(self, tank):
        if self.catalog is None:
            return 1, self.slot_prices.get(tank, ())
        model = self.catalog.get(self.owned_tanks.get(tank))
        return model["slots"] if model is not None else (0, ())

    def open_slot_count(self, tank):
        base, _ = self.slot_rule(tank)
        return self.slots.get(tank, base if self.catalog is not None else 0)

    def carried_records(self):
        for position, slot in sorted(self.carried_slots.items()):
            if slot is not None:
                item_id, standard, count = slot
                count -= self.carried_spent.get(item_id, 0)
                if count > 0:
                    yield (pb_bytes(1, item_id) + pb_uint(2, int(position)) + pb_uint(3, standard)
                           + pb_uint(4, count) + pb_uint(5, 0))
        for record in self.carried_items:
            if str(required_field(record, 2, 0)) in self.carried_slots:
                continue
            item_id = required_field(record, 1, 2).decode("utf-8")
            count = required_field(record, 4, 0) - self.carried_spent.get(item_id, 0)
            if count > 0:
                yield b"".join(pb_uint(4, count) if (field, wire) == (4, 0) else raw
                               for field, wire, _, raw in protobuf_fields(record))

    def carried_pack_frame(self):
        return frame(39, 0, pb_uint(1, 1) + b"".join(pb_bytes(2, item) for item in self.carried_records()))

    def ammo_shop_frame(self):
        return frame(36, 0, b"".join(pb_bytes(1, pb_uint(1, item) + pb_uint(2, item)
                                            + pb_uint(3, 0) + pb_uint(4, price))
                                     for item, price in AMMO_SHOP_PRICES.items()))

    def purchase_ammo(self, body, send):
        index, standard, count, _, pack, position = (required_field(body, field, 0) for field in range(1, 7))
        price = AMMO_SHOP_PRICES.get(standard)
        if index != standard or price is None or not 1 <= count <= 99 or pack not in (0, 1):
            raise ValueError("无效的道具购买请求")
        with self.lock:
            cost = count * price
            if self.balances is None or cost > self.balances[0]:
                raise ValueError("金币不足")
            before = self.warehouse_frame()
            carried_before = self.carried_pack_frame() if pack == 1 else None
            previous = self.balances, self.carried_slots, self.carried_spent, self.shop_items
            try:
                if pack == 0:
                    self.add_warehouse_item(standard, count)
                elif self.put_in_carried_slot(position, standard, count) != count:
                    raise ValueError("出战槽容量不足")
                self.balances = (self.balances[0] - cost, *self.balances[1:])
                after = self.warehouse_frame()
                self.save()
            except (OSError, ValueError):
                self.balances, self.carried_slots, self.carried_spent, self.shop_items = previous
                raise
            send_item_pack_changes(before, after, send)
            if carried_before is not None:
                send_item_pack_changes(carried_before, self.carried_pack_frame(), send)
            self.send_balance_changes(previous[0], send)
            return dict(standard=standard, count=count, pack=pack, cost=cost)

    def spend_carried_round(self, instances, standard):
        with self.lock:
            for record in self.carried_records():
                item_id = required_field(record, 1, 2).decode("utf-8")
                if item_id in instances and required_field(record, 3, 0) == standard:
                    previous = self.carried_spent
                    self.carried_spent = {**previous, item_id: previous.get(item_id, 0) + 1}
                    try:
                        self.save()
                    except OSError:
                        self.carried_spent = previous
                        raise
                    return item_id, required_field(record, 4, 0) - 1
        return None

    def carried_slot(self, position):
        return next((record for record in self.carried_records()
                     if required_field(record, 2, 0) == position), None)

    def set_carried_slot(self, position, standard, count):
        key = str(position)
        old = self.carried_slots.get(key)
        item_id = f"offline-carry-{position}-{standard}"
        self.carried_spent = dict(self.carried_spent)
        if old is not None:
            self.carried_spent.pop(old[0], None)
        self.carried_slots = {**self.carried_slots, key: (item_id, standard, count) if count else None}

    def put_in_carried_slot(self, position, standard, requested):
        limit = self.carry_limits.get(str(standard), 0)
        if not limit or position not in range(4):
            raise ValueError("这个道具不能放入出战槽")
        slot = self.carried_slot(position)
        current = 0
        if slot is not None:
            old_standard = required_field(slot, 3, 0)
            current = required_field(slot, 4, 0)
            if old_standard != standard:
                self.add_warehouse_item(old_standard, current)
                current = 0
        count = min(requested, limit - current)
        if count > 0:
            self.set_carried_slot(position, standard, current + count)
        return count

    def add_warehouse_item(self, standard, count):
        key = str(standard)
        self.shop_items = {**self.shop_items, key: self.shop_items.get(key, 0) + count}

    def move_carried_item(self, body, send):
        source_id = required_field(body, 1, 2).decode("utf-8")
        requested = required_field(body, 2, 0)
        origin, destination = (required_field(body, field, 0) for field in (3, 5))
        if not requested or self.warehouse is None:
            return
        with self.lock:
            before = self.warehouse_frame()
            carried_before = self.carried_pack_frame()
            previous = self.carried_slots, self.carried_spent, self.shop_items, self.warehouse_consumed
            try:
                if (origin, destination) == (0, 1):
                    source = next((item for field, wire, item, _ in protobuf_fields(before[4:])
                                   if (field, wire) == (2, 2)
                                   and required_field(item, 1, 2).decode("utf-8") == source_id), None)
                    if source is None:
                        return
                    available = required_field(source, 4, 0)
                    standard = required_field(source, 3, 0)
                    position = required_field(body, 6, 0)
                    count = self.put_in_carried_slot(position, standard, min(available, requested))
                    if count <= 0:
                        return
                    consumed = self.warehouse_consumed
                    self.warehouse_consumed = {**consumed, source_id: consumed.get(source_id, 0) + count}
                elif (origin, destination) == (1, 0):
                    position = required_field(body, 4, 0)
                    source = self.carried_slot(position)
                    if source is None or required_field(source, 1, 2).decode("utf-8") != source_id:
                        return
                    standard = required_field(source, 3, 0)
                    available = required_field(source, 4, 0)
                    count = min(available, requested)
                    self.set_carried_slot(position, standard, available - count)
                    self.add_warehouse_item(standard, count)
                else:
                    raise ValueError("无效的道具移动")
                after = self.warehouse_frame()
                self.save()
            except (OSError, ValueError):
                self.carried_slots, self.carried_spent, self.shop_items, self.warehouse_consumed = previous
                raise
            send_item_pack_changes(before, after, send)
            send_item_pack_changes(carried_before, self.carried_pack_frame(), send)
            return dict(standard=standard, origin=origin, position=position, count=count)

    def battle_loadout(self, tank):
        """Snapshot the selected instance while the garage state lock is held."""
        if self.reward_tank_expires.get(tank, math.inf) <= time.time():
            raise ValueError("该限时坦克已到期")
        standard = self.owned_tanks.get(tank)
        if tank not in self.parked.values() or standard not in self.battle_catalog.get("tanks", {}):
            raise ValueError("当前车辆没有可用的出战配置")
        parts = tuple((part, self.levels[tank, part]) for owner, part in self.parts
                      if owner == tank and self.flags[tank, part])
        crew = {key: member for key, member in (self.crew or {}).get("members", {}).items()
                if member["selected"]}
        levels = {tech: self.technology_changes.get(str(tech), values[0])
                  for tech, values in self.technology.items()}
        levels.update({int(tech): value for tech, value in self.technology_changes.items()})
        evolution = self.evolution_levels.get(tank, 0)
        result = self.calculate_battle_loadout(standard, evolution, parts, crew, levels)
        paint = self.paint_equipped.get(tank, 0)
        tech_rule = self.technology_catalog.get("tanks", {}).get(standard)
        if self.durability.get(tank, DURABILITY_MAX) < 50:
            raise ValueError("耐久不足50，请先在车库修复")
        result.update(tank_id=tank, name=self.player_name or self.base_player_name or "玩家", slots=self.open_slot_count(tank),
                      paint=paint if self.paint_is_owned(paint, int(time.time())) else 0,
                      stars=(self.technology_score(tech_rule, self.technology_changes) or 0) if tech_rule else 0,
                      vip=required_field(self.vip_status()[4:], 1, 0), items=tuple(self.carried_records()),
                      rank_level=self.military_profile()[0])
        return result

    def calculate_battle_loadout(self, standard, evolution, parts, crew, technology):
        catalog = self.battle_catalog
        shape, tier, nation, tank_type, tech_cap, base, tech_scales = catalog["tanks"][standard]
        bonuses = [[0, 0, 0] for _ in base]
        view_bonus = [0, 0, 0]

        for offset, scale in enumerate(tech_scales):
            tech = tank_type * 6 + offset
            level = min(tech_cap, technology.get(tech, 0))
            for prop, kind, value in catalog["tech"].get(f"{tech}/{level}/{nation}", ()):
                index = {401: 0, 402: 1, 403: 2, 404: 3, 405: 4, 406: 6}.get(prop)
                if index is not None:
                    bonuses[index][kind] += int(value * scale / 10000) if kind == 0 else value
        member_indices = {201: 0, 202: 1, 203: 2, 204: 3, 205: 4, 206: 6, 207: 14, 208: 12, 209: 18}
        skill_indices = {302: 11, 303: 8, 304: 15, 305: 10, 306: 17, 307: 13, 308: 7,
                         311: 0, 312: 1, 313: 2, 314: 3, 315: 4, 316: 6, 317: 14, 318: 12, 319: 18}
        skill_catalog = practice_crew_catalog()
        passive_skills, resistances, skill_members = {}, {}, {}
        commander = None
        for member in crew.values():
            level = min(member["level"], tier * 10) if tier <= 3 else member["level"]
            group = self.crew_info(member)[2]
            active_skill = skill_catalog["commanders"].get(str(member["std"]))
            if active_skill is not None:
                commander = (active_skill, max(1, min(80, member["level"])))
                skill_members[active_skill] = member["std"]
            for prop, kind, value in catalog["crew"].get(f"{group}/{level}", ()):
                if prop in member_indices:
                    bonuses[member_indices[prop]][kind] += value
            innate = CREW_INNATE_SKILLS.get(member["std"])
            for slot, skill_id, skill_level, _ in member["skills"]:
                # A legacy advance can duplicate a newly restored innate skill.
                # Keep the advance available for washing, but count its effect once.
                if skill_id == innate and slot != 0 and member["skills"][0][:2] == [0, innate]:
                    continue
                prop, kind, value = catalog["skills"].get(f"{skill_id}/{skill_level}", (0, 0, 0))
                if prop in skill_indices:
                    bonuses[skill_indices[prop]][kind] += value
                elif prop == 301:
                    durations = skill_catalog["resistances"].get(str(skill_id), ())
                    if durations:
                        effect, reduction = durations[min(len(durations), skill_level) - 1]
                        resistances[effect] = min(10000, resistances.get(effect, 0) + reduction)
                elif prop == 310 and str(skill_id) in skill_catalog["passive"]:
                    effective_level = min(80, skill_level)
                    if effective_level > passive_skills.get(skill_id, 0):
                        passive_skills[skill_id] = effective_level
                        skill_members[skill_id] = member["std"]
                elif prop == 309:
                    resistances["rotation_spread"] = resistances.get("rotation_spread", 0) + abs(value)
        part_indices = {701: 0, 702: 7, 703: 11, 704: 15, 707: 8, 708: 10, 709: 6, 710: 16,
                        711: 17, 712: 1, 713: 2, 714: 3, 715: 4, 717: 14, 718: 12, 719: 18, 720: 9}
        for part, level in parts:
            strengths = catalog["parts"].get(str(part), ())
            for prop, kind, value in strengths[level] if level < len(strengths) else ():
                if prop == 716:
                    view_bonus[kind] += value
                elif prop in part_indices:
                    bonuses[part_indices[prop]][kind] += value

        rank_bonuses = catalog["evolution"].get(f"{standard}/{evolution}", (0,) * 6)
        hp, front, side, rear, attack, speed = rank_bonuses
        base = [base[0] + hp, *base[1:]]
        final = [int((value + flat) * (10000 + percent) / 10000 + extra)
                 for value, (flat, percent, extra) in zip(base, bonuses)]
        # The garage adds these evolution fields after the general stat calculation.
        for index, value in ((1, attack), (2, front), (3, side), (4, rear), (6, speed)):
            final[index] += value
        view_flat, view_percent, view_extra = view_bonus
        view_distance = max(1, (PRACTICE_VIEW_DISTANCE + view_flat)
                            * (10000 + view_percent) / 10000 + view_extra)
        radius, ring_speed = max(1, final[16]), max(1, final[17])
        move_ring = max(0, final[15]) / 10000
        ring_scale = 0.85
        # The client multiplies the entire moving radius by R, including the already-scaled
        # static radius. Offset that term so the excess radius shrinks in the garage's aim time.
        move_spread = round(100 * radius * (move_ring + 1 - ring_scale))
        static_radius = radius * ring_scale / 100
        gun_control = catalog.get("gun_control", {}).get(standard)
        if gun_control is None:
            rotate_spread = max(0, round(10000 * (1.8 / ring_scale - static_radius)))
            fire_spread = max(0, round(10000 * (1.5 / ring_scale - static_radius)))
        else:
            rotate_spread, fire_spread, expansion_speed = gun_control
        rotate_spread = rotate_spread * max(0, 10000 - resistances.get("rotation_spread", 0)) // 10000
        ricochet_flat, ricochet_percent, ricochet_extra = bonuses[11]
        ricochet_base = catalog.get("ricochet_sides", {}).get(standard, (base[11], base[11]))
        ricochet_sides = [int((value + ricochet_flat) * (10000 + ricochet_percent) / 10000 + ricochet_extra)
                          for value in ricochet_base]
        properties = {0: final[0], 1: final[1], 2: final[7], 3: final[2], 4: final[3],
                      5: final[4], **{9 + face: max(0, min(10000, rate))
                                     for face, rate in enumerate((final[11], *ricochet_sides))},
                      14: max(0, min(10000, final[14])),
                      15: max(0, min(10000, final[18])), 16: max(0, min(10000, final[12])),
                      18: final[6], 19: final[8], 20: final[10],
                      21: radius, 22: move_spread, 23: rotate_spread, 24: fire_spread,
                      26: ring_speed, 35: round(ring_scale * 10000),
                      36: round(view_distance * 100)}
        if gun_control is not None:
            properties[25] = expansion_speed
        aim_seconds = move_ring * radius / ring_speed
        flame = catalog.get("flamethrowers", {}).get(standard)
        if flame:
            capacity, recharge_ms = flame
            properties.update({37: recharge_ms, 39: capacity, 40: FLAMETHROWER_RANGE * 100})
        magazine = catalog.get("magazines", {}).get(standard)
        if magazine:
            capacity, reload_ms = magazine
            properties.update({38: reload_ms, 39: capacity})
        artillery = catalog.get("artillery", {}).get(standard, 0)
        if artillery:
            properties[41] = artillery
        return {
            "shape": shape, "standard": int(standard), "type": tank_type, "tier": tier,
            "evolution": evolution, "parts": parts, "prop": properties, "crew": encode_crew_members(crew),
            "aim_seconds": aim_seconds, "crew_roles": frozenset(self.crew_info(m)[0] for m in crew.values()),
            "commander": commander, "crew_passives": passive_skills, "crew_resistances": resistances,
            "crew_skill_members": skill_members,
            "penetration": max(0, final[9]),
            "flame": flame,
            "magazine": magazine,
            "artillery": artillery / 100,
        }

    def random_bot_paint(self):
        if self.paint_catalog and random.randrange(5) == 0:
            return int(random.choice(tuple(self.paint_catalog)))
        return 0

    def encounter_bot_loadout(self, tier, name, hulls):
        tanks = self.battle_catalog["tanks"]
        choices = [str(index) for index in ENCOUNTER_RESEARCH_IDS
                   if str(index) in tanks and tanks[str(index)][1] == tier
                   and str(tanks[str(index)][0]) in hulls]
        if not choices:
            raise ValueError(f"No research-tree battle model for tier {tier}")
        # The baseline represents technology level 1 with no technology bonuses.
        result = self.calculate_battle_loadout(random.choice(choices), 0, (), {}, {})
        result["prop"][18] = ENCOUNTER_SPEEDS[result["type"]] * 1000
        rank = self.military_profile()[0]
        result.update(name=name, stars=0, slots=0, paint=0, vip=0,
                      rank_level=random.randint(max(1, rank - 2), min(len(RANK_XP), rank + 2)))
        return result

    def bot_battle_loadout(self, tier, name, hulls):
        catalog = self.battle_catalog
        # Only spawn playable low-tier models, never tutorial or NPC aliases.
        low_tiers = {1: {1, 39, 77, 65, 712}, 2: {2, 11, 40, 49, 78, 87, 103, 118}}
        candidates = []
        for standard, (shape, level, _, tank_type, cap, _, _) in catalog["tanks"].items():
            rule = self.catalog.get(standard, {}).get("parts")
            # TankList 500-530 includes mutation-only forms and a duplicate model.
            if 500 <= int(standard) <= 530 or shape in (1010002, 1020004, 1032003):
                continue
            if tier in low_tiers and int(standard) not in low_tiers[tier]:
                continue
            if level != tier or str(shape) not in hulls:
                continue
            parts = ()
            if rule and len(rule[0]) >= 7:
                parts = tuple((rule[0][slot], 5) for slot in (0, 1, 2, 6)
                              if len(catalog["parts"].get(str(rule[0][slot]), ())) > 5)
            ranks = tuple(rank for rank in range(1, 5) if f"{standard}/{rank}" in catalog["evolution"])
            candidates.append((standard, tank_type, cap, parts, ranks))
        if not candidates:
            raise ValueError(f"No compatible battle model for tier {tier}")
        # Low-tier models can lack an equipment or advancement table.
        quality = max((len(ranks), len(parts)) for _, _, _, parts, ranks in candidates)
        candidates = [row for row in candidates if (len(row[4]), len(row[3])) == quality]
        standard, tank_type, cap, parts, ranks = random.choice(candidates)
        crew = {}
        definitions = self.crew_catalog["members"]
        for role in range(4):
            key = random.choice([key for key, row in definitions.items() if row[0] == role and row[1] >= 3])
            if int(key) in CREW_INNATE_SKILLS:
                crew[key] = new_crew_member(int(key), level=80, selected=True)
                continue
            usable = [skill for skill in definitions[key][3] if f"{skill}/1" in catalog["skills"]]
            skills = [(slot, skill, 1, 0) for slot, skill in enumerate(dict.fromkeys(usable))]
            crew[key] = dict(std=int(key), exp=0, level=80, selected=1, slots=len(skills), skills=skills, advanced=0)
        result = self.calculate_battle_loadout(standard, random.choice(ranks or (0,)), parts, crew,
                                                dict.fromkeys(range(tank_type * 6, tank_type * 6 + 6), cap))
        player_rank = self.military_profile()[0]
        rank_level = random.randint(max(1, player_rank - 2), min(len(RANK_XP), player_rank + 2))
        result.update(name=name, stars=10, slots=len(parts), paint=self.random_bot_paint(),
                      vip=0, rank_level=rank_level)
        return result

    def part_record(self, key):
        replacements = {3: int(self.flags[key]), 4: self.levels[key]}
        if self.balances is not None:
            ids, _, costs = self.part_rule(key[0])
            if key[1] in ids:
                level = self.levels[key]
                coins, alloy, rate = costs[level] if level < len(costs) else (0, 0, 0)
                replacements.update({5: coins, 6: rate, 7: alloy})
        body = bytearray()
        for number, wire, _, raw in protobuf_fields(self.parts[key]):
            value = replacements.pop(number, None) if wire == 0 else None
            body.extend(pb_uint(number, value) if value is not None else raw)
        for number, value in replacements.items():
            body.extend(pb_uint(number, value))
        return bytes(body)

    @staticmethod
    def new_part_record(part_id):
        return pb_uint(1, part_id) + pb_uint(2, 1)

    def part_frame(self, key):
        return frame(35, 19, pb_bytes(1, key[0]) + pb_bytes(2, self.part_record(key)))

    def technology_record(self, tech_id):
        base_level, second_level = self.technology[tech_id]
        return pb_bytes(1, pb_uint(1, tech_id)
                        + pb_uint(2, self.technology_changes.get(str(tech_id), base_level))
                        + pb_uint(3, second_level))

    def technology_cooldown(self, tank_type, now):
        end, duration, diamonds = self.technology_cooldowns.get(str(tank_type), (0, 1, 0))
        return max(0, end - now), duration, diamonds

    def technology_cooldown_frame(self, now):
        body = bytearray()
        for tank_type in range(3):
            remaining, duration, diamonds = self.technology_cooldown(tank_type, now)
            # The client scales the displayed cost from the remaining time at receipt.
            cost = (diamonds * remaining + duration - 1) // duration
            body.extend(pb_bytes(1, pb_uint(1, tank_type) + pb_uint(2, remaining)
                                 + pb_uint(3, cost) + pb_uint(4, 0)))
        return frame(35, 16, body)

    def technology_cap(self, tank_type, part):
        tank_rules = self.technology_catalog["tanks"]
        owned = [tank_rules[tank] for tank in set(self.owned_tanks.values()) if tank in tank_rules]
        caps = [limits[part] for kind, *limits in owned if kind == tank_type]
        if caps or tank_type == 1 or (tank_type == 2 and any(tank[0] == 1 for tank in owned)):
            return max([10, *caps])
        return 0

    def technology_score(self, rule, changes):
        tank_type, *caps = rule
        tech_ids = range(tank_type * 6, tank_type * 6 + len(caps))
        if any(tech_id not in self.technology for tech_id in tech_ids):
            return None
        completion = sum(
            Fraction(min(changes.get(str(tech_id), self.technology[tech_id][0]), cap), cap)
            for tech_id, cap in zip(tech_ids, caps)
        )
        return (completion * 100) // len(caps)

    def send_technology_stars(self, tank_type, previous_levels, send):
        tank_rules = self.technology_catalog["tanks"]
        body = bytearray()
        for tank, standard_id in self.owned_tanks.items():
            rule = tank_rules.get(standard_id)
            if rule is None or rule[0] != tank_type:
                continue
            score = self.technology_score(rule, self.technology_changes)
            if score is not None and score != self.technology_score(rule, previous_levels):
                body.extend(pb_bytes(1, pb_bytes(1, tank) + pb_uint(2, score)))
        if body:
            send(frame(35, 21, bytes(body)))

    def technology_request(self, cmd, body, send):
        with self.lock:
            if not self.technology or self.balances is None:
                raise ValueError("科技数据尚未加载")
            now = int(time.time())
            item = required_field(body, 1, 0)
            cooldowns = dict(self.technology_cooldowns)
            changes = dict(self.technology_changes)
            coins = 0
            level = None
            if cmd == 9:
                if not 0 <= item < 3:
                    raise ValueError("无效的科技类别")
                tank_type = item
            else:
                if item not in self.technology or required_field(body, 2, 0) != 0:
                    raise ValueError("无效的科技项目")
                tank_type, part = divmod(item, 6)
            key = str(tank_type)
            remaining, duration, clear_cost = self.technology_cooldown(tank_type, now)
            diamonds = (clear_cost * remaining + duration - 1) // duration
            coin_shortfall = 0
            if cmd == 9:
                if remaining == 0:
                    send(self.technology_cooldown_frame(now))
                    return {}
                cooldowns.pop(key, None)
            else:
                current = changes.get(str(item), self.technology[item][0])
                level = current + 1 if cmd == 3 else required_field(body, 3, 0)
                costs = self.technology_catalog["costs"][str(item)]
                if not current < level <= min(len(costs), self.technology_cap(tank_type, part)):
                    raise ValueError("科技等级超出当前可升级范围")
                rows = costs[current:level]
                coins = sum(row[0] for row in rows)
                if cmd == 3:
                    if remaining:
                        raise ValueError("科技正在冷却")
                    _, seconds, cost = rows[0]
                    if seconds:
                        cooldowns[key] = (now + seconds, seconds, cost)
                else:
                    diamonds += sum(row[2] for row in rows)
                    coin_shortfall = max(0, coins - self.balances[0])
                    # 70.2 coins per diamond, rounded up using integer arithmetic.
                    diamonds += (coin_shortfall * 5 + 350) // 351
                    if cmd == 10:
                        values = (item, 0, level, coins, diamonds)
                        send(frame(35, 18, b"".join(
                            pb_uint(field, value) for field, value in enumerate(values, 1)
                        )))
                        return dict(tech_id=item, level=level, coins=coins, diamonds=diamonds,
                                    coin_shortfall=coin_shortfall)
                    if required_field(body, 4, 0) != coins:
                        raise ValueError("科技费用已更新，请重新确认")
                    coins -= coin_shortfall
                    cooldowns.pop(key, None)
                changes[str(item)] = level
            previous = self.balances, self.technology_changes, self.technology_cooldowns
            balance = self.balances[0] - coins, self.balances[1] - diamonds, self.balances[2]
            if min(balance) < 0:
                raise ValueError("货币不足，无法完成科技强化")
            self.balances, self.technology_changes, self.technology_cooldowns = balance, changes, cooldowns
            try:
                rewards = self.save_task_events({"technology": 1} if level is not None else {})
            except (OSError, ValueError):
                self.balances, self.technology_changes, self.technology_cooldowns = previous
                raise
            self.send_balance_changes(previous[0], send)
            self.send_task_reward(rewards, send)
            if level is not None:
                send(frame(35, 7, self.technology_record(item)))
                self.send_technology_stars(tank_type, previous[1], send)
            if cmd == 9 or cooldowns != previous[2]:
                send(self.technology_cooldown_frame(now))
            return dict(tank_type=tank_type, tech_id=item if level is not None else None,
                        level=level, coins=coins, diamonds=diamonds, coin_shortfall=coin_shortfall)

    def military_profile(self):
        return military_rank(self.tasks.get("rank_xp", 0))

    def send_military_profile(self, send):
        level, xp, target, title = self.military_profile()
        send(frame(21, 103, pb_uint(1,level) + pb_uint(2,target) + pb_bytes(3,title)))
        send(frame(21, 104, pb_uint(1,xp)))
        send(self.vip_status())
        self.fuel_status(self.fuel_now(), send)

    def battle_stats(self):
        life = self.tasks.get("lifetime", {})
        extra = self.tasks.get("battle_extras", {})
        return {9: life.get("wins", 0), 10: life.get("battles", 0),
                11: extra.get("last", "1970-01-01 00:00:00"),
                12: life.get("kills", 0), 13: str(life.get("damage", 0)),
                14: extra.get("peak", 0), 15: extra.get("deaths", 0),
                16: life.get("round_kills", 0), 17: extra.get("mvp", 0),
                18: extra.get("shots", 0), 19: extra.get("hits", 0)}

    def send_battle_stats(self, send):
        stats = self.battle_stats()
        for cmd, keys in enumerate(((10, 9, 17), (11,), (12, 16), (13, 14), (15,), (18,), (19,)), 108):
            body = b"".join((pb_bytes if key in (11, 13) else pb_uint)(i, stats[key])
                            for i, key in enumerate(keys, 1))
            send(frame(21, cmd, body))

    def send_snapshot_frame(self, packet, send):
        with self.lock:
            kind = tuple(packet[2:4])
            if kind == (25, 103):
                # The client only repositions mode cards present in this list.
                entries = [raw for number, wire, value, raw in protobuf_fields(packet[4:])
                           if (number, wire) != (1, 2) or required_field(value, 1, 0) != 4]
                entries.append(pb_bytes(1, pb_uint(1, 4) + pb_uint(2, 0) + pb_uint(3, 24)))
                send(frame(25, 103, b"".join(entries)))
            elif packet == self.warehouse and (self.shop_items or self.warehouse_consumed):
                send(self.warehouse_frame())
            elif packet == self.carried_pack and (self.carried_slots or self.carried_spent):
                send(self.carried_pack_frame())
            elif kind == (40, 0) and self.crew is not None:
                body = encode_crew_members(self.crew["members"]) + pb_uint(2, self.crew["capacity"])
                send(frame(40, 0, body))
            elif kind == (35, 0):
                if self.expire_reward_tanks():
                    self.save()
                send(self.tank_list_frame(packet))
            elif kind == (35, 12) and self.paint_catalog:
                send(self.paint_inventory_frame())
            elif kind == (35, 3) and self.carport_prices:
                send(frame(35, 3, b"".join(
                    pb_bytes(1, self.parked_record(position, tank))
                    for position, tank in sorted(self.parked.items())
                )))
            elif kind == (35, 19):
                tank, part_id, _ = self.decode_part_frame(packet)
                send(self.part_frame((tank, part_id)))
            elif kind == (35, 6) and self.technology_changes and self.technology:
                send(frame(35, 6, b"".join(self.technology_record(tech_id)
                                            for tech_id in sorted(self.technology))))
            elif kind == (35, 20):
                tank = required_field(packet[4:], 1, 2).decode("utf-8")
                send(self.slot_frame(tank))
            elif self.balances is not None and kind == (21, 100):
                summoner = required_field(packet[4:], 1, 2)
                coins, _, alloy = self.balances
                values = {6: coins, 7: self.fuel_now()["amount"], 24: alloy}
                if not self.research_exp_deferred:
                    values[8] = self.research_exp
                updated = b"".join(
                    pb_bytes(22,self.created) if (number,wire)==(22,2) else
                    pb_bytes(3, self.player_name) if (number, wire) == (3, 2) and self.player_name else
                    pb_uint(number, values[number]) if wire == 0 and number in values else raw
                    for number, wire, _, raw in protobuf_fields(summoner)
                )
                level, xp, target, title = self.military_profile()
                updated = b"".join(raw for key, _, _, raw in protobuf_fields(updated)
                                   if key not in (4,5,20,21,26))
                updated += pb_uint(26, self.medals)
                updated += pb_uint(4,level) + pb_uint(5,xp) + pb_uint(20,target) + pb_bytes(21,title)
                stats = self.battle_stats()
                if stats[10]:
                    updated = b"".join(raw for key, _, _, raw in protobuf_fields(updated) if key not in stats)
                    updated += b"".join((pb_bytes if key in (11, 13) else pb_uint)(key, value)
                                        for key, value in stats.items())
                body = b"".join(
                    pb_bytes(1, updated) if (number, wire) == (1, 2) else raw
                    for number, wire, _, raw in protobuf_fields(packet[4:])
                )
                send(frame(21, 100, body))
            elif kind == (21, 107) and self.evolution_catalog:
                send(frame(21, 107, pb_uint(1, self.research_exp)))
            elif self.balances is not None and kind == (38, 1):
                send(frame(38, 1, pb_uint(1, self.balances[1])))
            else:
                send(packet)

    def fuel_now(self, now=None):
        now = int(time.time()) if now is None else now
        day = (datetime.fromtimestamp(now, SHOP_TIMEZONE) -
               timedelta(hours=SHOP_RESET_HOUR)).date().isoformat()
        fuel = dict(self.fuel)
        if fuel["day"] != day:
            fuel.update(day=day, bought=0)
        if fuel["amount"] >= FUEL_RECOVERY_CAP:
            fuel["next"] = 0
        elif not fuel["next"]:
            fuel["next"] = now + FUEL_RECOVERY_SECONDS
        elif now >= fuel["next"]:
            recovered = 1 + (now - fuel["next"]) // FUEL_RECOVERY_SECONDS
            fuel["amount"] = min(FUEL_RECOVERY_CAP, fuel["amount"] + recovered)
            fuel["next"] = (0 if fuel["amount"] == FUEL_RECOVERY_CAP
                            else fuel["next"] + recovered * FUEL_RECOVERY_SECONDS)
        return fuel

    def fuel_status(self, fuel, send):
        remaining = max(0, fuel["next"] - int(time.time()))
        send(frame(49, 1, pb_uint(1, FUEL_RECOVERY_SECONDS) + pb_uint(2, remaining)))
        limit = FUEL_PURCHASE_LIMIT + self.vip_level()
        values = (2, FUEL_PRICE, FUEL_PURCHASE_AMOUNT, limit,
                  max(0, limit - fuel["bought"]), limit, limit)
        send(frame(49, 0, b"".join(pb_uint(i, value) for i, value in enumerate(values, 1))))

    def save_fuel(self, fuel, balances):
        previous = self.fuel, self.balances
        self.fuel, self.balances = fuel, balances
        try:
            self.save()
        except OSError:
            self.fuel, self.balances = previous
            raise

    def purchase_fuel(self, send):
        with self.lock:
            fuel = self.fuel_now()
            if fuel["bought"] >= FUEL_PURCHASE_LIMIT + self.vip_level():
                self.fuel_status(fuel, send)
                raise ValueError("今日购买次数已用尽")
            if self.balances is None or self.balances[1] < FUEL_PRICE:
                raise ValueError("钻石不足")
            previous = self.balances
            coins, diamonds, alloy = previous
            fuel["bought"] += 1
            fuel["amount"] += FUEL_PURCHASE_AMOUNT
            fuel["next"] = 0
            self.save_fuel(fuel, (coins, diamonds - FUEL_PRICE, alloy))
            self.send_balance_changes(previous, send)
            send(frame(21, 106, pb_uint(1, fuel["amount"])))
            self.fuel_status(fuel, send)

    def free_fuel_offers(self, now):
        local = datetime.fromtimestamp(now, SHOP_TIMEZONE)
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        day = local.date().isoformat()
        claimed = self.fuel.get("free_claims", {})
        for index, (start_hour, end_hour) in enumerate(FREE_FUEL_WINDOWS, 1):
            start = midnight + timedelta(hours=start_hour)
            end = midnight + timedelta(hours=end_hour)
            offer_id = int(local.strftime("%Y%m%d")) * 10 + index
            if claimed.get(str(index)) == day:
                status, deadline, label = 5, start + timedelta(days=1), "已领取"
            elif local < start:
                status, deadline, label = 1, start, "未开放"
            elif local < end:
                status, deadline, label = 4, end, ""
            else:
                status, deadline, label = 1, start + timedelta(days=1), "本档已结束"
            description = f"{start_hour:02d}:00–{end_hour:02d}:00  免费燃油 {FREE_FUEL_AMOUNT} 点"
            if label:
                description += f"  {label}"
            yield offer_id, index, day, status, max(0, int(deadline.timestamp()) - now), description

    def free_fuel_activity_frame(self, now=None):
        now = int(time.time()) if now is None else now
        activity = pb_uint(1, FREE_FUEL_ACTIVITY) + pb_uint(2, 1) + pb_uint(3, 3)
        reward = pb_uint(1, 2) + pb_uint(2, FREE_FUEL_AMOUNT)
        for offer_id, index, _, status, remaining, description in self.free_fuel_offers(now):
            entry = (pb_uint(1, offer_id) + pb_uint(2, index) + pb_bytes(3, "免费燃油补给")
                     + pb_bytes(4, description) + pb_uint(5, 0) + pb_uint(8, remaining)
                     + pb_uint(9, 0) + pb_uint(10, status) + pb_bytes(11, reward) + pb_uint(12, 0))
            activity += pb_bytes(4, entry)
        return frame(60, 2, pb_bytes(1, activity))

    def claim_free_fuel(self, offer_id, send, now=None):
        now = int(time.time()) if now is None else now
        with self.lock:
            for current_id, index, day, status, _, _ in self.free_fuel_offers(now):
                if current_id == offer_id and status == 4:
                    break
            else:
                raise ValueError("当前补给已领取或已结束")
            fuel = self.fuel_now(now)
            fuel["amount"] += FREE_FUEL_AMOUNT
            fuel["next"] = 0
            fuel["free_claims"] = {**fuel.get("free_claims", {}), str(index): day}
            self.save_fuel(fuel, self.balances)
            send(frame(21, 106, pb_uint(1, fuel["amount"])))
            self.fuel_status(fuel, send)
            return fuel["amount"]

    def use_battle_fuel(self, rotation=None):
        fuel = self.fuel_now()
        if not fuel["amount"]:
            raise ValueError("燃油不足，请先补充燃油")
        fuel["amount"] -= 1
        if fuel["amount"] < FUEL_RECOVERY_CAP and not fuel["next"]:
            fuel["next"] = int(time.time()) + FUEL_RECOVERY_SECONDS
        previous = self.map_rotation
        if rotation is not None:
            self.map_rotation = rotation
        try:
            self.save_fuel(fuel, self.balances)
        except (ValueError, OSError):
            self.map_rotation = previous
            raise
        return fuel

    def encounter_quota(self):
        day = datetime.now(SHOP_TIMEZONE).date().isoformat()
        attempts = self.encounter_attempts
        if attempts.get("day") != day:
            attempts = {"day": day, "free": 0, "paid": 0}
        free_limit = self.vip_level()
        if attempts["free"] < free_limit:
            price = 0
        elif attempts["paid"] < len(ENCOUNTER_PRICES):
            price = ENCOUNTER_PRICES[attempts["paid"]]
        else:
            price = None
        return attempts, free_limit, price

    def encounter_status(self):
        attempts, free_limit, price = self.encounter_quota()
        used = attempts["free"] + attempts["paid"]
        # The panel compares total uses to field 1 to choose the free label.
        fields = (free_limit + attempts["paid"], used, free_limit + len(ENCOUNTER_PRICES),
                  0, price or 0, 0, 1)
        return frame(75, 1, b"".join(pb_uint(i, value) for i, value in enumerate(fields, 1)))

    def encounter_price(self):
        _, _, price = self.encounter_quota()
        if price is None:
            raise ValueError("今日遭遇战次数已用完")
        if self.balances[1] < price:
            raise ValueError(f"钻石不足，本次遭遇战需要{price}钻石")
        return price

    def use_encounter_attempt(self, expected_price, *, sweep=False, rotation=None):
        # Under the depot lock. Charge only after validating the battle or sweep.
        price = self.encounter_price()
        if price != expected_price:
            raise ValueError("遭遇战费用已更新，请重新确认")
        attempts, _, _ = self.encounter_quota()
        key = "paid" if price else "free"
        previous = (self.encounter_attempts, self.balances, self.map_rotation, self.research_exp,
                    self.tasks, self.vip_recharge)
        coins, diamonds, alloy = self.balances
        coins += ENCOUNTER_SWEEP_COINS if sweep else 0
        if coins > 2147483647:
            raise ValueError("金币已达上限")
        self.balances = (coins, diamonds - price, alloy)
        research_awarded = 0
        if sweep:
            research_awarded = min(ENCOUNTER_SWEEP_EXP, 2147483647 - self.research_exp)
            self.research_exp += research_awarded
            self.credit_task_rank(ENCOUNTER_SWEEP_EXP)
        self.encounter_attempts = {**attempts, key: attempts[key] + 1}
        if rotation is not None:
            self.map_rotation = rotation
        try:
            self.save()
        except (OSError, ValueError):
            (self.encounter_attempts, self.balances, self.map_rotation, self.research_exp,
             self.tasks, self.vip_recharge) = previous
            raise
        return research_awarded

    def roulette_day(self):
        day = (datetime.now(SHOP_TIMEZONE) - timedelta(hours=SHOP_RESET_HOUR)).date().isoformat()
        if self.roulette.get("day") == day:
            return self.roulette
        return {"day": day, "shots": [0, 0, 0], "refreshes": [0, 0, 0]}

    def open_roulette_module(self, send):
        if self.warehouse is not None:
            send(frame(65, 1, pb_uint(1, 50) + pb_uint(2, 0) + pb_uint(3, 0)))
            self.roulette_status(self.roulette_day(), send)

    def roulette_status(self, state, send):
        send(frame(66, 1, b"".join(pb_bytes(i, pb_uint(1, 0) + pb_uint(2, 0))
                                   for i in range(1, 10))))
        send(frame(66, 5, b"".join(pb_bytes(i, pb_uint(1, count) + pb_uint(2, ROULETTE_DAILY_LIMIT))
                                   for i, count in enumerate(state["shots"], 1))))

    def roulette_board(self, tier, state):
        seed = f'{state["day"]}/{tier}/{state["refreshes"][tier]}'
        pool = list(ROULETTE_POOLS[tier])
        random.Random(seed).shuffle(pool)
        return pool

    def send_roulette_board(self, tier, state, send):
        ticket = ROULETTE_TICKETS[tier]
        body = pb_uint(1, tier + 1) + pb_uint(2, 3) + pb_uint(3, 1)
        for item, count in self.roulette_board(tier, state):
            body += pb_bytes(4, pb_uint(1, item) + pb_uint(2, count) + pb_uint(3, int(item == 8023)))
        values = (10, ROULETTE_REFRESH_PRICES[tier], ticket, 1, ticket, 10)
        body += b"".join(pb_uint(i, value) for i, value in enumerate(values, 5))
        send(frame(66, 2, body))
        self.roulette_status(state, send)
        self.refresh_roulette_ammo(self.warehouse_frame(), send)

    def refresh_roulette_ammo(self, inventory, send):
        # The client's inventory update handler also refreshes the ammo label.
        for field, wire, record, _ in protobuf_fields(inventory[4:]):
            if (field, wire) == (2, 2):
                item_id = required_field(record, 1, 2)
                count = required_field(record, 4, 0)
                send(frame(39, 4, pb_uint(1, 0) + pb_bytes(2, item_id) + pb_uint(4, count)))
                break

    def roulette_request(self, tier, cmd, send):
        with self.lock:
            state = self.roulette_day()
            if cmd == 1:
                self.send_roulette_board(tier, state, send)
                return
            if cmd == 3:
                send(frame(66, 4, pb_bytes(1, "")))
                return
            if self.balances is None or self.warehouse is None:
                raise ValueError("车库数据尚未载入")
            state = {**state, "shots": list(state["shots"]), "refreshes": list(state["refreshes"])}
            before = self.warehouse_frame()
            balances = list(self.balances)
            items = dict(self.shop_items)
            consumed = dict(self.warehouse_consumed)
            positions = []
            if cmd == 5:
                currency = min(tier, 1)
                cost = ROULETTE_REFRESH_PRICES[tier]
                if balances[currency] < cost:
                    raise ValueError("刷新靶盘所需货币不足")
                balances[currency] -= cost
                state["refreshes"][tier] += 1
            else:
                count = 1 if cmd == 2 else 10
                if state["shots"][tier] + count > ROULETTE_DAILY_LIMIT:
                    raise ValueError("今天的打靶次数已用完")
                ticket = ROULETTE_TICKETS[tier]
                remaining = count
                for field, wire, record, _ in protobuf_fields(before[4:]):
                    if (field, wire) != (2, 2) or required_field(record, 3, 0) != ticket:
                        continue
                    use = min(remaining, required_field(record, 4, 0))
                    instance = required_field(record, 1, 2).decode("utf-8")
                    consumed[instance] = consumed.get(instance, 0) + use
                    remaining -= use
                    if remaining == 0:
                        break
                if remaining:
                    raise ValueError(f"{ROULETTE_TICKET_NAMES[tier]}不足")
                state["shots"][tier] += count
                board = self.roulette_board(tier, state)
                positions = random.choices(range(len(board)), k=count)
                prizes = {}
                for position in positions:
                    item, amount = board[position]
                    prizes[item] = prizes.get(item, 0) + amount
                    key = str(item)
                    items[key] = items.get(key, 0) + amount
            previous = self.roulette, self.balances, self.shop_items, self.warehouse_consumed
            self.roulette, self.balances = state, tuple(balances)
            self.shop_items, self.warehouse_consumed = items, consumed
            try:
                after = self.warehouse_frame()
                self.save()
            except (OSError, ValueError):
                self.roulette, self.balances, self.shop_items, self.warehouse_consumed = previous
                raise
            self.send_balance_changes(previous[1], send)
            if positions:
                self.roulette_status(state, send)
                send(frame(66, 3 if cmd == 2 else 6, b"".join(pb_uint(1, p) for p in positions)))
            else:
                self.send_roulette_board(tier, state, send)
            send_item_pack_changes(before, after, send)
            if positions:
                self.refresh_roulette_ammo(after, send)
                return prizes

    def mailbox_page(self, cursor=None):
        ids = list(reversed(self.mailbox))
        start = ids.index(cursor) + 1 if cursor in ids else 0
        body = pb_uint(1, len(ids))
        for mail_id in ids[start:start + 20]:
            mail = self.mailbox[mail_id]
            entry = pb_bytes(1, mail_id) + pb_uint(2, int(mail["read"]))
            entry += pb_bytes(3, mail["title"]) + pb_bytes(4, mail["body"])
            for position, (item, count) in mail["items"].items():
                entry += pb_bytes(5, pb_uint(1, int(position)) + pb_uint(2, item) + pb_uint(3, count))
            entry += pb_uint(6, 1) + pb_bytes(7, mail["time"])
            body += pb_bytes(2, entry)
        return frame(45, 3, body)

    def mailbox_request(self, cmd, body, send):
        with self.lock:
            if cmd == 4:
                kept = {key: mail for key, mail in self.mailbox.items() if mail["items"]}
                if kept != self.mailbox:
                    previous = self.mailbox
                    self.mailbox = kept
                    try:
                        self.save()
                    except OSError:
                        self.mailbox = previous
                        raise
                    send(frame(45, 2))
                    send(self.mailbox_page())
                return
            mail_id = required_field(body, 1, 2).decode("utf-8")
            if cmd == 1:
                send(self.mailbox_page(mail_id))
                return
            mail = self.mailbox.get(mail_id)
            if mail is None:
                if cmd == 2:
                    send(frame(45, 5, pb_bytes(1, mail_id)))
                return
            if cmd == 2 and mail["items"]:
                raise ValueError("请先领取邮件附件")
            if cmd == 5 and mail["read"]:
                return

            previous = self.mailbox, self.shop_items, self.balances
            self.mailbox = dict(self.mailbox)
            before = after = None
            try:
                if cmd == 2:
                    del self.mailbox[mail_id]
                elif cmd == 5:
                    self.mailbox[mail_id] = {**mail, "read": True}
                elif cmd == 3:
                    position = required_field(body, 2, 0)
                    items = dict(mail["items"])
                    attachment = items.pop(str(position), None)
                    if attachment is not None:
                        item, count = attachment
                        if item == 1:
                            if self.balances is None or self.balances[0] + count > 2147483647:
                                raise ValueError("金币余额已达上限")
                            self.balances = (self.balances[0] + count, *self.balances[1:])
                        else:
                            if self.warehouse is None:
                                raise ValueError("仓库尚未载入")
                            before = self.warehouse_frame()
                            key = str(item)
                            self.shop_items = {**self.shop_items, key: self.shop_items.get(key, 0) + count}
                            after = self.warehouse_frame()
                        self.mailbox[mail_id] = {**mail, "read": True, "items": items}
                    else:
                        return
                self.save()
            except (OSError, ValueError):
                self.mailbox, self.shop_items, self.balances = previous
                raise
            if cmd == 2:
                send(frame(45, 5, pb_bytes(1, mail_id)))
            elif cmd == 3:
                if before is not None:
                    send_item_pack_changes(before, after, send)
                elif self.balances != previous[2]:
                    self.send_balance_changes(previous[2], send)
                send(frame(45, 6, pb_bytes(1, mail_id) + pb_uint(2, position)))

    def vip_level(self):
        return max(i for i, threshold in enumerate(VIP_THRESHOLDS) if self.vip_recharge >= threshold)

    def vip_day(self):
        return (datetime.now(SHOP_TIMEZONE) - timedelta(hours=VIP_RESET_HOUR)).date().isoformat()

    def ensure_vip_mail(self):
        # The caller holds the state lock through generation and the mailbox snapshot.
        day = self.vip_day()
        level = self.vip_level()
        if not level or self.vip_daily.get("mail_day", "") >= day:
            return False
        mail_id = "vip-" + day
        coins, boxes, _, ammo, count = VIP_BENEFITS[level]
        attachments = [(1, coins), (VIP_CANNON_BOX, boxes), (ammo, count)]
        mail = {
            "title": f"VIP{level}每日权益",
            "body": "请领取今天的VIP金币、炮弹礼包及打靶弹。每日早上6点刷新。",
            "time": f"{day} 06:00:00", "read": False,
            "items": {str(index): [item, amount] for index, (item, amount)
                      in enumerate((row for row in attachments if row[1]), 1)},
        }
        previous = self.vip_daily, self.mailbox
        self.vip_daily = {**self.vip_daily, "mail_day": day}
        self.mailbox = {**self.mailbox, mail_id: mail}
        try:
            self.save()
        except OSError:
            self.vip_daily, self.mailbox = previous
            raise
        return True

    def vip_revives_used(self, day):
        return self.vip_daily.get("revives", 0) if self.vip_daily.get("revive_day") == day else 0

    def spend_vip_revive(self):
        with self.lock:
            day = self.vip_day()
            spent = self.vip_revives_used(day)
            if spent >= VIP_BENEFITS[self.vip_level()][2]:
                return False
            previous = self.vip_daily
            self.vip_daily = {**self.vip_daily, "revive_day": day, "revives": spent + 1}
            try:
                self.save()
            except OSError:
                self.vip_daily = previous
                raise
            return True

    def vip_status(self):
        level = self.vip_level()
        return frame(37, 0, pb_uint(1, level) + pb_uint(2, self.vip_recharge - VIP_THRESHOLDS[level]))

    def vip_catalog_frame(self):
        body = bytearray(pb_uint(1, len(VIP_THRESHOLDS) - 1))
        previous = 0
        for level, threshold in enumerate(VIP_THRESHOLDS):
            record = pb_uint(1, level) + pb_uint(2, 1) + pb_uint(3, threshold - previous)
            coins, boxes, revives, ammo, shots = VIP_BENEFITS[level]
            descriptions = () if not level else (
                f"每日金币 {coins}", f"每日VIP炮弹箱 {boxes}",
                f"每日免费复活 {revives} 次", f"每日{VIP_TARGET_NAMES[ammo]}打靶弹 {shots} 发",
                f"每日可购买燃油 {FUEL_PURCHASE_LIMIT + level} 次",
                "每日 06:00 通过邮件发放金币、炮弹箱和打靶弹",
            )
            for description in descriptions:
                record += pb_bytes(5, pb_bytes(1, description))
            body.extend(pb_bytes(2, record))
            previous = threshold
        return frame(37, 1, bytes(body))

    def rename_request(self, cmd, body, send):
        with self.lock:
            if self.balances is None:
                raise ValueError("个人信息尚未加载")
            if cmd == 3:
                send(frame(21, 115, pb_uint(1, 1) + pb_uint(2, RENAME_PRICE)))
                return
            name = required_field(body, 1, 2).decode("utf-8").strip()
            if not 1 <= len(name) <= 16 or any(not (c.isalnum() or c in "_-") for c in name):
                raise ValueError("请输入 1 至 16 个汉字、字母、数字、下划线或连字符")
            if name == (self.player_name or self.base_player_name):
                send(frame(21, 117, pb_bytes(1, name)))
                return
            coins, diamonds, alloy = self.balances
            if diamonds < RENAME_PRICE:
                raise ValueError("钻石不足")
            previous = self.balances, self.player_name
            self.balances, self.player_name = (coins, diamonds - RENAME_PRICE, alloy), name
            try:
                self.save()
            except OSError:
                self.balances, self.player_name = previous
                raise
            self.send_balance_changes(previous[0], send)
            send(frame(21, 117, pb_bytes(1, name)))

    def settings_frame(self):
        return frame(41, 0, b"".join(pb_bytes(1, pb_uint(1, i) + pb_uint(2, v))
                                      for i, v in enumerate(self.settings)))

    def maintenance_request(self, kind, body, send):
        with self.lock:
            if kind == 41:
                updated = self.settings.copy()
                for key, wire, row, _ in protobuf_fields(body):
                    if (key, wire) != (1, 2):
                        continue
                    index, value = required_field(row, 1, 0), required_field(row, 2, 0)
                    if index >= len(updated) or value not in (0, 1):
                        raise ValueError("无效设置")
                    updated[index] = value
                old, self.settings = self.settings, updated
                try:
                    self.save()
                except OSError:
                    self.settings = old
                    raise
                send(self.settings_frame())
                return
            tank = required_field(body, 1, 2).decode("utf-8")
            if tank not in self.owned_tanks:
                raise ValueError("未拥有该车辆")
            current, price = self.repair_quote(tank)
            if not price:
                send(self.durability_frame(tank))
                return
            previous = self.balances
            if previous is None or previous[0] < price:
                raise ValueError("金币不足，无法修复")
            self.durability[tank] = DURABILITY_MAX
            self.balances = (previous[0] - price, *previous[1:])
            try:
                self.save()
            except OSError:
                self.durability[tank], self.balances = current, previous
                raise
            self.send_balance_changes(previous, send)
            send(self.durability_frame(tank))

    def repair_quote(self, tank):
        current = self.durability.get(tank, DURABILITY_MAX)
        tier = self.battle_catalog["tanks"][self.owned_tanks[tank]][1] if current < DURABILITY_MAX else 1
        return current, (DURABILITY_MAX - current) * max(1, int(tier)) * REPAIR_COINS_PER_TIER

    def durability_frame(self, tank):
        current, price = self.repair_quote(tank)
        return frame(35, 8, pb_bytes(1, tank) + pb_uint(2, current) + pb_uint(3, price))

    def apply_wear(self, tank, deaths):
        wear = WEAR_PER_MATCH + deaths * WEAR_PER_DEATH
        self.durability = {**self.durability, tank: max(0, self.durability.get(tank, DURABILITY_MAX) - wear)}
        if self.settings[0]:
            _, price = self.repair_quote(tank)
            if self.balances[0] >= price:
                self.balances = (self.balances[0] - price, *self.balances[1:])
                self.durability[tank] = DURABILITY_MAX

    def purchased_record(self, tank):
        expires = self.reward_tank_expires.get(tank)
        remaining = max(1, expires - int(time.time())) if expires else 0
        return pb_bytes(1, pb_bytes(1,tank) + pb_uint(2,int(tank)) + pb_uint(3,DURABILITY_MAX)
                        + pb_uint(5, remaining) + b"".join(pb_uint(i,0) for i in (4,6,7,8,9,11)))

    def buy_special_tank(self, body, send):
        tank = str(required_field(body,1,0))
        with self.lock:
            if tank in self.owned_tanks or tank in self.owned_tanks.values():
                raise ValueError("已拥有该坦克")
            price = self.special_prices.get(tank,0)
            models = self.battle_catalog.get("tanks",{})
            if tank not in SPECIAL_PURCHASE or price <= 0 or tank not in models:
                raise ValueError("该坦克暂未开放购买")
            currency, level, material, count = SPECIAL_PURCHASE[tank]
            if max((models[t][1] for t in self.owned_tanks.values() if t in models),default=0) < level:
                raise ValueError("研发等级不足")
            old = self.balances
            balances = list(old)
            if balances[currency] < price:
                raise ValueError("钻石不足" if currency == 1 else "合金不足")
            balances[currency] -= price
            original = self.warehouse_consumed
            consumed = dict(original)
            if count:
                before = self.warehouse_frame()
                for k,w,v,_ in protobuf_fields(before[4:]):
                    if (k,w)!=(2,2) or required_field(v,3,0)!=material:
                        continue
                    item = required_field(v,1,2).decode()
                    used = min(count,required_field(v,4,0))
                    consumed[item] = consumed.get(item,0)+used
                    count -= used
                    if not count:
                        break
                if count:
                    raise ValueError("研发图纸不足")
            self.balances = tuple(balances)
            self.warehouse_consumed = consumed
            self.purchased_tanks.add(tank)
            self.owned_tanks[tank] = tank
            self.evolution_levels[tank] = 0
            try:
                added = self.tank_list_frame(frame(35,0,self.purchased_record(tank)), include_saved=False)
                if material:
                    after = self.warehouse_frame()
                self.save()
            except Exception:
                self.warehouse_consumed = original
                self.balances = old
                self.purchased_tanks.remove(tank)
                del self.owned_tanks[tank], self.evolution_levels[tank]
                raise
            self.send_balance_changes(old,send)
            if material:
                send_item_pack_changes(before,after,send)
            send(frame(35,1,added[4:]))

    def tank_list_frame(self, packet, include_saved=True):
        body = bytearray()
        now = int(time.time())
        records = packet[4:]
        if include_saved:
            records += b"".join(self.purchased_record(t) for t in sorted(self.purchased_tanks,key=int))
        for number, wire, value, raw in protobuf_fields(records):
            if (number, wire) == (2, 0) and self.carport_prices:
                body.extend(pb_uint(2, self.carports))
                continue
            if (number, wire) != (1, 2):
                body.extend(raw)
                continue
            tank = required_field(value, 1, 2).decode("utf-8")
            slot_count = self.open_slot_count(tank)
            keys = {key for key in self.parts if key[0] == tank}
            paint = self.paint_equipped.get(tank)
            if paint is not None and not self.paint_is_owned(paint, now):
                paint = 0
            rule = self.technology_catalog.get("tanks", {}).get(self.owned_tanks[tank])
            score = None if rule is None else self.technology_score(rule, self.technology_changes)
            evolution = self.evolution_levels.get(tank, 0)
            durable, expense = self.repair_quote(tank)
            fields = bytearray()
            existing = set()
            for member, kind, component, encoded in protobuf_fields(value):
                if (member, kind) == (10, 2):
                    key = tank, required_field(component, 1, 0)
                    existing.add(key)
                    fields.extend(pb_bytes(10, self.part_record(key)) if key in keys else encoded)
                elif kind == 0 and member in (3, 4):
                    fields.extend(pb_uint(member, durable if member == 3 else expense))
                elif (member, kind) == (9, 0) and slot_count:
                    fields.extend(pb_uint(9, slot_count))
                elif (member, kind) == (6, 0) and paint is not None:
                    fields.extend(pb_uint(6, paint))
                elif (member, kind) == (8, 0) and score is not None:
                    fields.extend(pb_uint(8, score))
                elif (member, kind) == (11, 0):
                    fields.extend(pb_uint(11, evolution))
                else:
                    fields.extend(encoded)
            for key in self.parts:
                if key in keys and key not in existing:
                    fields.extend(pb_bytes(10, self.part_record(key)))
            body.extend(pb_bytes(1, bytes(fields)))
        return frame(35, 0, bytes(body))

    def paint_is_owned(self, item, now):
        expires = self.paint_owned.get(str(item))
        return expires is not None and (expires == 0 or expires > now)

    @staticmethod
    def paint_record(item, remaining):
        return pb_bytes(1, pb_uint(1, 0) + pb_uint(2, item) + pb_uint(3, remaining))

    def paint_inventory_frame(self):
        now = int(time.time())
        return frame(35, 12, b"".join(
            self.paint_record(int(item), max(0, expires - now))
            for item, expires in self.paint_owned.items() if self.paint_is_owned(item, now)
        ))

    def paint_request(self, cmd, body, send):
        with self.lock:
            now = int(time.time())
            if cmd == 5:
                item = required_field(body, 2, 0)
                offer = self.paint_catalog.get(str(item))
                if required_field(body, 1, 0) != 0 or offer is None or self.balances is None:
                    raise ValueError("此涂装暂不可购买")
                coins, diamonds, duration = offer
                if required_field(body, 3, 0) != duration:
                    raise ValueError("涂装有效期有误，请重新选择")
                if self.paint_is_owned(item, now):
                    raise ValueError("已拥有此涂装")
                previous = self.balances, self.paint_owned, self.paint_equipped
                balance = self.balances[0] - coins, self.balances[1] - diamonds, self.balances[2]
                if min(balance) < 0:
                    raise ValueError("余额不足，无法购买涂装")
                self.balances = balance
                self.paint_owned = {**self.paint_owned, str(item): now + duration if duration else 0}
                self.paint_equipped = {tank: paint for tank, paint in self.paint_equipped.items()
                                       if paint != item}
                try:
                    self.save()
                except OSError:
                    self.balances, self.paint_owned, self.paint_equipped = previous
                    raise
                self.send_balance_changes(previous[0], send)
                send(frame(35, 13, self.paint_record(item, duration)))
                return dict(paint_id=item, coins=coins, diamonds=diamonds)

            tank = required_field(body, 1, 2).decode("utf-8")
            item = required_field(body, 3, 0)
            if required_field(body, 2, 0) != 0 or tank not in self.owned_tanks:
                raise ValueError("无法为此坦克更换涂装")
            if item and not self.paint_is_owned(item, now):
                raise ValueError("涂装尚未购买或已过期")
            if self.paint_equipped.get(tank) != item:
                previous = self.paint_equipped
                self.paint_equipped = {**self.paint_equipped, tank: item}
                try:
                    self.save()
                except OSError:
                    self.paint_equipped = previous
                    raise
            send(frame(35, 9, pb_bytes(1, tank) + pb_uint(2, 0) + pb_uint(3, item)))
            return dict(tank=tank, paint_id=item)

    def apply_request(self, request, send):
        tank = required_field(request[4:], 1, 2).decode("utf-8")
        part_id = required_field(request[4:], 2, 0)
        key = tank, part_id
        equipped = request[3] == 13
        with self.lock:
            if key not in self.parts or not required_field(self.parts[key], 2, 0):
                raise ValueError("part is not available for this tank")
            previous = self.flags[key]
            if previous != equipped:
                if equipped:
                    for group in self.exclusive_part_groups(tank):
                        if part_id in group and any(self.flags.get((tank, other))
                                                    for other in group if other != part_id):
                            raise ValueError("请先卸下同类型配件")
                    if sum(flag for (owner, _), flag in self.flags.items()
                           if owner == tank) >= self.open_slot_count(tank):
                        raise ValueError("no available equipment slot")
                self.flags[key] = equipped
                try:
                    self.save()
                except (OSError, ValueError):
                    self.flags[key] = previous
                    raise
            send(self.part_frame(key))
        return tank, part_id, previous, equipped

    def slot_frame(self, tank):
        return frame(35, 20, pb_bytes(1, tank) + pb_uint(2, self.open_slot_count(tank)))

    def send_balance_changes(self, previous, send):
        for old, balance, kind in zip(previous, self.balances, ((21, 105), (38, 1), (21, 118))):
            if old != balance:
                send(frame(*kind, pb_uint(1, balance)))

    def task_day(self):
        return (datetime.now(SHOP_TIMEZONE) - timedelta(hours=TASK_RESET_HOUR)).date().isoformat()

    def current_single_battle_kill_tasks(self):
        claimed = set(self.tasks.get("claimed", ()))
        return {kind: next((task for task in TASK_GROUPS[kind]
                            if task[2] == "round_kills" and task[0] not in claimed), None)
                for kind in (11, 12)}

    def single_battle_kill_progress(self, current_tasks):
        progress = self.tasks.get("single_battle_kill_progress")
        if progress is not None:
            return dict(progress)
        # Preserve a pre-upgrade record for the current stage only.
        best = self.tasks.get("lifetime", {}).get("round_kills", 0)
        return {str(kind): min(best, task[3]) for kind, task in current_tasks.items() if task}

    def task_list_frame(self):
        with self.lock:
            day = self.task_day()
            current = self.tasks.get("day") == day
            today = self.tasks.get("today", {}) if current else {}
            lifetime = {**self.tasks.get("lifetime", {}), "mvp": self.tasks.get("battle_extras", {}).get("mvp", 0)}
            claimed = self.tasks.get("claimed", [])
            challenges_claimed = self.tasks.get("challenges_claimed", []) if current else []
            kill_tasks = self.current_single_battle_kill_tasks()
            kill_progress = self.single_battle_kill_progress(kill_tasks)
            groups = []
            for order, (kind, tasks) in enumerate(TASK_GROUPS.items(), 1):
                icon = {6: 1, 7: 2, 9: 3}.get(kind, 0)
                group = pb_uint(1, kind) + pb_uint(2, order) + pb_uint(3, icon)
                for item_order, (task_id, title, event, threshold, rewards) in enumerate(tasks, 1):
                    progress = min(threshold, (today if kind in (6, 7) else lifetime).get(event, 0))
                    status = 2
                    if kind in kill_tasks and event == "round_kills":
                        active = kill_tasks[kind]
                        if task_id in claimed:
                            progress = threshold
                        elif active and task_id == active[0]:
                            progress = kill_progress.get(str(kind), 0)
                        else:
                            progress, status = 0, 1
                    if progress == threshold:
                        done = challenges_claimed if kind == 7 else claimed
                        status = 5 if kind == 6 or task_id in done else 4
                    description = TASK_DESCRIPTIONS[event].format(threshold)
                    if kind in (11, 12):
                        description = {
                            "battles": "参与{0}次战斗",
                            "wins": "胜出{0}场战斗" if kind == 11 else "取得{0}次胜利",
                            "kills": "累计击杀{0}人",
                            "round_kills": "单场击杀{0}人",
                            "recruit": "招募乘员{0}次",
                            "mvp": "累计获得{0}次MVP",
                        }[event].format(threshold)
                    if status == 1 and kind in kill_tasks and event == "round_kills":
                        description += "（领取前一档单场击杀奖励后开启）"
                    if kind == 6:
                        description += "，完成后自动发奖"
                    elif kind == 7:
                        description += "（每天 6 点重置）"
                    item = pb_uint(1, task_id) + pb_uint(2, item_order)
                    item += pb_bytes(3, title) + pb_bytes(4, description)
                    item += pb_uint(5, icon) + pb_uint(6, threshold) + pb_uint(7, progress)
                    item += pb_uint(8, 0) + pb_uint(9, 0) + pb_uint(10, status) + pb_uint(12, 0)
                    for reward, count in rewards:
                        item += pb_bytes(11, pb_uint(1, reward) + pb_uint(2, count))
                    group += pb_bytes(4, item)
                groups.append(pb_bytes(1, group))
            return frame(60, 1, b"".join(groups))

    def save_task_events(self, events, *, battle=None):
        # Call under the same lock as the operation producing the events.
        previous = self.tasks, self.balances, self.research_exp, self.shop_items
        previous_durability = self.durability
        previous_vip = self.vip_recharge
        granted = {}
        if battle is not None:
            extra = dict(self.tasks.get("battle_extras", {}))
            for k in ("deaths", "mvp", "shots", "hits"):
                extra[k] = extra.get(k, 0) + battle[k]
            extra["peak"] = max(extra.get("peak", 0), events["damage"])
            extra["last"] = datetime.now(SHOP_TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")
            old_level, total, _, _ = self.military_profile()
            base, bonus = rank_gain(events, battle, self.vip_level(), total)
            total += base + bonus
            promotions = military_rank(total)[0] - old_level
            self.tasks = {**self.tasks, "battle_extras": extra, "rank_xp": total,
                          "rank_gain": [base, bonus]}
        if events:
            day = self.task_day()
            prior_today = self.tasks.get("today", {}) if self.tasks.get("day") == day else {}
            today = dict(prior_today)
            lifetime = dict(self.tasks.get("lifetime", {}))
            for event, count in events.items():
                if event == "round_kills":
                    kill_tasks = self.current_single_battle_kill_tasks()
                    kill_progress = self.single_battle_kill_progress(kill_tasks)
                    for kind, task in kill_tasks.items():
                        if task:
                            key = str(kind)
                            kill_progress[key] = min(task[3], max(kill_progress.get(key, 0), count))
                    self.tasks = {**self.tasks, "single_battle_kill_progress": kill_progress}
                    lifetime[event] = max(count, lifetime.get(event, 0))
                else:
                    lifetime[event] = lifetime.get(event, 0) + count
                    today[event] = today.get(event, 0) + count
            for _, _, event, threshold, rewards in DAILY_TASKS:
                if prior_today.get(event, 0) < threshold <= today.get(event, 0):
                    for reward, count in rewards:
                        granted[reward] = granted.get(reward, 0) + count
            self.tasks = {**self.tasks, "day": day, "today": today, "lifetime": lifetime}
            if previous[0].get("day") != day:
                self.tasks.pop("challenges_claimed", None)
        try:
            if battle is not None:
                self.vip_recharge = min(2147483647, previous_vip + 25 * promotions)
            if MEDAL_BOX in granted:
                self.grant_daily_medal_box()
            self.apply_task_rewards(granted)
            if battle is not None:
                self.research_exp = min(2147483647, self.research_exp + battle_base_experience(events, battle))
            if battle and battle.get("tank"):
                self.apply_wear(battle["tank"], battle["deaths"])
            self.save()
        except (ValueError, OSError, KeyError):
            self.vip_recharge = previous_vip
            self.durability = previous_durability
            self.tasks, self.balances, self.research_exp, self.shop_items = previous
            raise
        return granted

    def credit_task_rank(self, amount):
        before, total, _, _ = self.military_profile()
        after, total, _, _ = military_rank(total + amount)
        self.tasks = {**self.tasks, "rank_xp": total}
        self.vip_recharge = min(2147483647, self.vip_recharge + 25 * (after - before))

    def apply_task_rewards(self, rewards):
        if not rewards:
            return
        coins, diamonds, alloy = self.balances
        self.balances = (coins + rewards.get(1, 0), diamonds, alloy + rewards.get(5, 0))
        if rewards.get(3):
            self.research_exp += rewards[3]
            self.credit_task_rank(rewards[3])
        if max(*self.balances, self.research_exp) > 2147483647:
            raise ValueError("任务奖励超出余额上限")

    def send_task_reward(self, rewards, send):
        if MEDAL_BOX in rewards:
            send(self.warehouse_frame())
        if rewards.get(3):
            send(frame(21, 107, pb_uint(1, self.research_exp)))
            self.send_military_profile(send)
        if rewards:
            send(gift_reward_frame(rewards))

    def claim_task(self, body, send):
        kind = required_field(body, 1, 0)
        task_id = required_field(body, 2, 0)
        result = pb_uint(1, kind) + pb_uint(2, task_id)
        with self.lock:
            task = next((row for row in TASK_GROUPS.get(kind, ()) if row[0] == task_id), None)
            current = self.tasks.get("day") == self.task_day()
            claim_key = "challenges_claimed" if kind == 7 else "claimed"
            progress = {**self.tasks.get("lifetime", {}), "mvp": self.tasks.get("battle_extras", {}).get("mvp", 0)}
            claimed = self.tasks.get(claim_key, [])
            if kind == 7:
                progress = self.tasks.get("today", {}) if current else {}
                claimed = claimed if current else []
            sequential = task is not None and kind in (11, 12) and task[2] == "round_kills"
            reached = progress.get(task[2], 0) if task else 0
            if sequential:
                kill_tasks = self.current_single_battle_kill_tasks()
                kill_progress = self.single_battle_kill_progress(kill_tasks)
                reached = kill_progress.get(str(kind), 0) if task == kill_tasks[kind] else 0
            if kind == 6 or task is None:
                error = "该任务不可手动领取"
            elif task_id in claimed:
                error = "该任务奖励已经领取"
            elif sequential and task != kill_tasks[kind]:
                error = "请先领取前一档单场击杀奖励"
            elif reached < task[3]:
                error = "任务尚未完成"
            else:
                previous = self.tasks, self.balances, self.research_exp, self.shop_items, self.vip_recharge
                rewards = dict(task[4])
                items = {reward: count for reward, count in rewards.items() if reward > 5}
                before_warehouse = self.warehouse_frame() if items else None
                try:
                    self.apply_task_rewards(rewards)
                    self.shop_items = dict(self.shop_items)
                    for reward, count in items.items():
                        key = str(reward)
                        self.shop_items[key] = self.shop_items.get(key, 0) + count
                    warehouse = self.warehouse_frame() if items else None
                    self.tasks = {**self.tasks, claim_key: [*claimed, task_id]}
                    if sequential:
                        kill_progress.pop(str(kind), None)
                        self.tasks["single_battle_kill_progress"] = kill_progress
                    self.save()
                except (ValueError, OSError):
                    self.tasks, self.balances, self.research_exp, self.shop_items, self.vip_recharge = previous
                    raise
                send(frame(60, 3, result + pb_uint(3, 5)))
                self.send_balance_changes(previous[1], send)
                if warehouse is not None:
                    send_item_pack_changes(before_warehouse, warehouse, send)
                self.send_task_reward(rewards, send)
                # The draw reply updates the rendered row, while tabs rebuild from the task list.
                send(self.task_list_frame())
                return
            send(frame(60, 3, result + pb_uint(3, 2) + pb_bytes(4, error)))
            if task_id in claimed:
                send(self.task_list_frame())

    def crew_info(self, member):
        return self.crew_catalog["members"][str(member["std"])]

    def normalize_crew_roster(self):
        if self.crew is None:
            return
        self.crew["capacity"] = max(CREW_CAPACITY, self.crew["capacity"])
        for member_id, member in self.crew["members"].items():
            if member["level"] >= CREW_LEVEL_CAP:
                member.update(level=CREW_LEVEL_CAP, exp=0)
            innate = CREW_INNATE_SKILLS.get(member["std"])
            if innate is None:
                continue
            skills = member["skills"]
            if skills and tuple(skills[0][:2]) == (0, innate) and skills[0][3] == 0:
                continue
            # Original slots use index zero for the innate skill and 1–4 for advances.
            # Keep old skill IDs, levels and any paid wash preview when shifting the slots.
            pending = self.crew["wash"].get(member_id)
            shifted = [[slot, skill, level, group]
                       for slot, (_, skill, level, group) in enumerate(skills, 1)]
            if pending:
                old_slot, old_skill, replacement = pending
                for new_slot, previous in enumerate(skills, 1):
                    if previous[0] == old_slot and previous[1] == old_skill:
                        self.crew["wash"][member_id] = [new_slot, old_skill, replacement]
                        break
            member["skills"] = [[0, innate, member["level"], 0], *shifted]
            member["slots"] = len(member["skills"])

    def crew_skill_group(self, skill):
        _, standard, level, group = skill
        if not group and standard in CREW_INNATE_SKILLS.values():
            return self.crew_catalog["skills"].get(str(standard), {}).get(str(level), group)
        return group

    def crew_property(self, member):
        need, experience, cost = self.crew_catalog["properties"][str(self.crew_info(member)[2])][str(member["level"])]
        return (0, experience, cost) if member["level"] >= CREW_LEVEL_CAP else (need, experience, cost)

    def reset_crew_day(self):
        now = datetime.now(SHOP_TIMEZONE)
        current = (now - timedelta(hours=CREW_RESET_HOUR)).date().isoformat()
        if "wash_used" not in self.crew:
            # Legacy saves may already have advanced the date at 05:00. Keep
            # those recruitment counts until the new 06:00 boundary.
            if now.hour == SHOP_RESET_HOUR and self.crew["day"] == now.date().isoformat():
                self.crew["day"] = current
            self.crew["wash_used"] = 0
        if self.crew["day"] != current:
            self.crew.update(day=current, draws=[0, 0, 0], free=[0, 0, 0], wash_used=0)

    def crew_recruit_status(self, send):
        self.reset_crew_day()
        prices = b"".join(pb_uint(i, amount) for i, amount in enumerate(CREW_RECRUIT_PRICES, 1))
        send(frame(40, 6, prices + b"".join(pb_bytes(i, "") for i in range(4, 7))))
        for kind, (used, limit) in enumerate(zip(self.crew["free"], CREW_FREE_DRAWS)):
            send(frame(40, 7, pb_uint(1, kind) + pb_uint(2, used) + pb_uint(3, limit) + pb_uint(4, 0)))

    def crew_request(self, command, data, send):
        with self.lock:
            if self.crew is None or self.crew_catalog is None or self.balances is None:
                raise ValueError("成员数据尚未载入")
            if command == 3:
                self.crew_recruit_status(send)
                return
            before = deepcopy(self.crew)
            previous, previous_medals = self.balances, self.medals
            try:
                if command == 2:
                    packets = self.recruit_crew(data)
                else:
                    member_id = required_field(data, 1, 2).decode("utf-8")
                    member = self.crew["members"].get(member_id)
                    if member is None:
                        raise ValueError("找不到该成员")
                    if command == 4:
                        _, exp, cost = self.crew_property(member)
                        send(frame(40, 9, pb_bytes(1, member_id) + pb_uint(2, exp) + pb_uint(3, cost)))
                        return
                    if command == 0:
                        packets = self.select_crew(member_id, member, bool(required_field(data, 2, 0)))
                    elif command == 1:
                        packets = self.level_crew(member_id, member, data)
                    elif command == 8:
                        packets = self.advance_crew(member_id, member, data)
                    else:
                        packets = self.wash_crew(command, member_id, member, data)
                rewards = self.save_task_events({"recruit": 1} if command == 2 else {})
            except (ValueError, OSError, KeyError):
                self.crew, self.balances, self.medals = before, previous, previous_medals
                raise
            self.send_balance_changes(previous, send)
            self.send_task_reward(rewards, send)
            for packet in packets:
                send(packet)
            if command == 2:
                self.crew_recruit_status(send)

    def select_crew(self, member_id, member, selected):
        packets = []
        role = self.crew_info(member)[0]
        if selected:
            if role not in range(4):
                raise ValueError("该成员不能上阵")
            for other_id, other in self.crew["members"].items():
                if other_id != member_id and other["selected"] and self.crew_info(other)[0] == role:
                    other["selected"] = False
                    packets.append(frame(40, 3, pb_bytes(1, other_id) + pb_uint(2, 0)))
        member["selected"] = selected
        return packets + [frame(40, 3, pb_bytes(1, member_id) + pb_uint(2, selected))]

    def charge_crew(self, currency, cost):
        updated = list(self.balances)
        if updated[currency] < cost:
            raise ValueError("金币不足" if currency == 0 else "钻石不足")
        updated[currency] -= cost
        self.balances = tuple(updated)

    def advance_crew(self, member_id, member, data):
        stage = member["advanced"]
        rules = CREW_ADVANCE.get(member["std"])
        if not rules:
            raise ValueError("该成员不能进阶")
        if not 0 <= stage < len(rules):
            raise ValueError("该成员已满阶")
        required, count, medals, coins = rules[stage]
        if member["level"] < required:
            raise ValueError(f"成员达到{required}级后才能进阶")
        donors = [v.decode("utf-8") for i,w,v,_ in protobuf_fields(data) if (i,w)==(2,2)]
        roster = self.crew["members"]
        if len(donors) != count or len(set(donors)) != count or member_id in donors:
            raise ValueError(f"请选择{count}名同名成员")
        for key in donors:
            if key not in roster or CREW_NAME_GROUP.get(roster[key]["std"]) != CREW_NAME_GROUP[member["std"]]:
                raise ValueError("同名成员不足或已被消耗，请重新选择")
            if roster[key]["selected"]:
                raise ValueError("上阵成员不能作为进阶材料")
        if self.medals < medals:
            raise ValueError(f"进阶勋章不足，需要{medals}枚")
        pool = self.crew_info(member)[4][stage]
        used = {self.crew_skill_group(skill) for skill in member["skills"]}
        slot = stage + int(member["std"] in CREW_INNATE_SKILLS)
        level = member["level"]
        choices = []
        for sid in self.crew_catalog["wash_pools"].get(str(pool), ()):
            group = self.crew_catalog["skills"].get(str(sid), {}).get(str(level))
            if group and group not in used:
                choices.append([slot, sid, level, group])
        if not choices:
            raise ValueError("该成员没有可用的进阶技能")
        self.charge_crew(0, coins)
        self.medals -= medals
        for key in donors:
            del roster[key]
            self.crew["wash"].pop(key, None)
        self.crew["wash"].pop(member_id, None)
        member["skills"].append(random.choice(choices))
        member.update(advanced=stage + 1, slots=len(member["skills"]))
        return [frame(21, 119, pb_uint(1, self.medals)),
                frame(40, 2, b"".join(pb_bytes(1, key) for key in donors)),
                frame(40, 13, encode_crew_members({member_id: member}))]

    def level_crew(self, member_id, member, data):
        need, _, cost = self.crew_property(member)
        if not need:
            raise ValueError("该成员已达 80 级上限")
        donors = [value.decode("utf-8") for field, wire, value, _ in protobuf_fields(data)
                  if (field, wire) == (2, 2)]
        members = self.crew["members"]
        if not donors or len(donors) != len(set(donors)) or member_id in donors:
            raise ValueError("请选择有效的培养材料")
        if any(donor not in members or members[donor]["selected"] for donor in donors):
            raise ValueError("上阵成员不能作为培养材料")
        self.charge_crew(0, cost * len(donors))
        experience = member["exp"] + sum(self.crew_property(members[donor])[1] for donor in donors)
        while need and experience >= need:
            member["level"] += 1
            experience -= need
            need = self.crew_property(member)[0]
        member["exp"] = experience if need else 0
        for skill in member["skills"]:
            if str(member["level"]) in self.crew_catalog["skills"].get(str(skill[1]), {}):
                skill[2] = member["level"]
        for donor in donors:
            del members[donor]
            self.crew["wash"].pop(donor, None)
        result = pb_bytes(1, member_id) + pb_uint(2, member["exp"]) + pb_uint(3, member["level"])
        updates = [frame(40, 4, result), frame(40, 2, b"".join(pb_bytes(1, donor) for donor in donors))]
        if member["skills"]:
            updates.extend(frame(40, 5, pb_bytes(1, member_id) + pb_bytes(2, encode_crew_skill(skill))
                                 + pb_uint(3, 0)) for skill in member["skills"])
        return updates

    def recruit_crew(self, data):
        kind = required_field(data, 1, 0)
        free = bool(required_field(data, 2, 0))
        if not 0 <= kind < len(CREW_RECRUIT_PRICES):
            raise ValueError("未知的成员补给档位")
        self.reset_crew_day()
        count = 10 if kind == 2 else 1
        members = self.crew["members"]
        if len(members) + count > self.crew["capacity"]:
            raise ValueError("成员栏位不足")
        cap = CREW_RECRUIT_LIMITS[kind]
        if cap and self.crew["draws"][kind] >= cap:
            raise ValueError("已达今日成员补给次数")
        if free:
            if self.crew["free"][kind] >= CREW_FREE_DRAWS[kind]:
                raise ValueError("今日免费补给次数已用完")
            self.crew["free"][kind] += 1
        else:
            self.charge_crew(1, CREW_RECRUIT_PRICES[kind])
        self.crew["draws"][kind] += 1
        roster = self.crew_catalog["members"]
        qualities = (0, 1, 2) if kind < 2 else (1, 2, 3)
        pool = [int(std) for std, (role, quality, prop, _, _) in roster.items()
                if role in range(4) and quality in qualities
                and "1" in self.crew_catalog["properties"].get(str(prop), {})
                and (kind != 0 or role != 3)]
        if not pool:
            raise ValueError("成员补给名单为空")
        added = {}
        for _ in range(count):
            member_id = "localcrew" + str(self.crew["next"])
            self.crew["next"] += 1
            added[member_id] = new_crew_member(random.choice(pool))
        members.update(added)
        result = pb_uint(1, kind) + b"".join(pb_bytes(2, member_id) for member_id in added)
        return [frame(40, 1, encode_crew_members(added)), frame(40, 8, result)]

    def wash_crew(self, command, member_id, member, data):
        old = required_field(data, 2, 0)
        skill = next((skill for skill in member["skills"] if skill[1] == old and skill[3]), None)
        if skill is None:
            raise ValueError("该技能无法洗练")
        index, _, level, _ = skill
        if command == 10:
            new = required_field(data, 3, 0)
            if self.crew["wash"].get(member_id) != [index, old, new]:
                raise ValueError("洗练结果已失效")
            new_group = self.crew_catalog["skills"][str(new)][str(level)]
            replacement = [index, new, level, new_group]
            member["skills"][member["skills"].index(skill)] = replacement
            del self.crew["wash"][member_id]
            return [frame(40, 5, pb_bytes(1, member_id)
                          + pb_bytes(2, encode_crew_skill(replacement)) + pb_uint(3, 1))]
        advanced = member["advanced"]
        if not 1 <= advanced <= 4:
            raise ValueError("该成员还未解锁洗练")
        info = self.crew_info(member)
        price = info[3][advanced - 1]
        pool_stage = index if member["std"] in CREW_INNATE_SKILLS else advanced
        pool = self.crew_catalog["wash_pools"].get(str(info[4][pool_stage - 1]), ())
        known = {entry[1] for entry in member["skills"]}
        other_types = {self.crew_skill_group(entry) for entry in member["skills"] if entry is not skill}
        candidates = []
        for skill_id in pool:
            levels = self.crew_catalog["skills"].get(str(skill_id), {})
            if (skill_id not in known and str(advanced) in levels and str(level) in levels
                    and levels[str(level)] not in other_types):
                candidates.append(skill_id)
        if price < 0 or not candidates:
            raise ValueError("没有可洗练的技能")
        self.reset_crew_day()
        if self.crew["wash_used"] >= CREW_WASH_DAILY_LIMIT:
            raise ValueError("今日成员洗练已达10次，北京时间06:00重置")
        self.charge_crew(1, price)
        self.crew["wash_used"] += 1
        preview = random.sample(candidates, min(5, len(candidates)))
        new = random.choice(preview)
        self.crew["wash"][member_id] = [index, old, new]
        body = pb_bytes(1, member_id) + pb_uint(2, old) + pb_uint(3, new)
        body += b"".join(pb_uint(4, skill_id) for skill_id in preview) + pb_uint(5, level)
        return [frame(40, 14, body)]

    def refresh_shop_day(self):
        # 当前时间往前推 SHOP_RESET_HOUR 小时再取日期 —— 05:00 之后才算新的一天。
        day = (datetime.now(SHOP_TIMEZONE) - timedelta(hours=SHOP_RESET_HOUR)).date().isoformat()
        if day != self.shop_day:
            self.shop_day, self.shop_bought = day, {}

    def gift_shop_frame(self):
        self.refresh_shop_day()
        # The existing client reserves index zero when rendering page items.
        sentinel = pb_uint(1, 0) + pb_bytes(2, "") + pb_bytes(3, "")
        sentinel += b"".join(pb_uint(i, 0) for i in range(4, 11))
        packages = [pb_bytes(1, sentinel)]
        for item, (name, description, icon, currency, price, limit, reward, amount) in GIFT_SHOP.items():
            package = pb_uint(1, item) + pb_bytes(2, name) + pb_bytes(3, description)
            fields = (icon, currency, price, limit, self.shop_bought.get(str(item), 0), 1, 0)
            package += b"".join(pb_uint(i, value) for i, value in enumerate(fields, 4))
            package += pb_bytes(11, pb_uint(1, reward) + pb_uint(2, amount))
            packages.append(pb_bytes(1, package))
        return frame(69, 3, b"".join(packages))

    def warehouse_frame(self):
        changes = {int(item): delta for item, delta in self.shop_items.items()}
        entries = []
        used_positions = set()
        used_ids = set()
        for field, wire, record, _ in protobuf_fields(self.warehouse[4:]):
            if (field, wire) != (2, 2):
                continue
            item = required_field(record, 3, 0)
            position = required_field(record, 2, 0)
            item_id = required_field(record, 1, 2)
            used_positions.add(position)
            used_ids.add(item_id)
            delta = changes.pop(item, 0) - self.warehouse_consumed.get(item_id.decode("utf-8"), 0)
            if delta:
                count = required_field(record, 4, 0) + delta
                if not 0 <= count <= self.warehouse_catalog.get(str(item), (0, 999))[1]:
                    raise ValueError("仓库道具数量超出范围")
                if count == 0:
                    continue
                record = b"".join(pb_uint(4, count) if (i, w) == (4, 0) else raw
                                  for i, w, _, raw in protobuf_fields(record))
            entries.append(pb_bytes(2, record))
        for item, count in sorted(changes.items()):
            item_id = str(item).encode("ascii")
            count -= self.warehouse_consumed.get(str(item), 0)
            if not 0 <= count <= self.warehouse_catalog.get(str(item), (0, 999))[1]:
                raise ValueError("仓库道具数量超出范围")
            if count == 0:
                continue
            position = next(i for i in range(len(used_positions) + 1) if i not in used_positions)
            used_positions.add(position)
            if item_id in used_ids:
                raise ValueError("仓库道具编号冲突")
            used_ids.add(item_id)
            record = pb_bytes(1, item_id) + pb_uint(2, position) + pb_uint(3, item)
            entries.append(pb_bytes(2, record + pb_uint(4, count) + pb_uint(5, 0)))
        return frame(39, 0, pb_uint(1, 0) + b"".join(entries))

    def buy_gift(self, sku, send):
        with self.lock:
            if sku not in GIFT_SHOP or self.balances is None or self.warehouse is None:
                raise ValueError("商品不可购买")
            _, _, _, currency, price, limit, reward, amount = GIFT_SHOP[sku]
            self.refresh_shop_day()
            key = str(sku)
            bought = self.shop_bought.get(key, 0)
            if bought >= limit:
                send(self.gift_shop_frame())
                raise ValueError("已达今日限购")
            updated = list(self.balances)
            if updated[currency - 1] < price:
                raise ValueError("游戏货币不足")
            updated[currency - 1] -= price
            crew_packet = None
            next_crew = self.crew
            if reward in SHOP_CREW:
                std, name = SHOP_CREW[reward]
                members = self.crew["members"]
                if len(members) >= self.crew["capacity"]:
                    raise ValueError("成员栏位不足")
                if str(std) not in self.crew_catalog["members"]:
                    raise ValueError("成员资料缺失")
                serial = self.crew["next"]
                while "localcrew" + str(serial) in members:
                    serial += 1
                added = {"localcrew" + str(serial): new_crew_member(std)}
                next_crew = {**self.crew, "members": {**members, **added}, "next": serial + 1}
                crew_packet = frame(40, 1, encode_crew_members(added))
            inventory = reward not in (5, 7) and crew_packet is None
            before_warehouse = self.warehouse_frame() if inventory else None
            previous = self.balances, self.shop_bought, self.shop_items, self.crew, self.medals
            self.shop_bought = {**self.shop_bought, key: bought + 1}
            self.crew = next_crew
            if reward == 5:
                updated[2] += amount
            elif reward == 7:
                self.medals += amount
            elif inventory:
                key = str(reward)
                self.shop_items = {**self.shop_items, key: self.shop_items.get(key, 0) + amount}
            self.balances = tuple(updated)
            try:
                if max(*updated, self.medals) > 2147483647:
                    raise ValueError("余额已达上限")
                warehouse = self.warehouse_frame() if inventory else None
                self.save()
            except Exception:
                self.balances, self.shop_bought, self.shop_items, self.crew, self.medals = previous
                raise
            self.send_balance_changes(previous[0], send)
            if reward == 7:
                send(frame(21, 119, pb_uint(1, self.medals)))
            if warehouse is not None:
                send_item_pack_changes(before_warehouse, warehouse, send)
            if crew_packet is not None:
                send(crew_packet)
            send(self.gift_shop_frame())
            send(gift_reward_frame({reward: amount}))

    def evolve_tank(self, body, send):
        tank = required_field(body, 1, 2).decode("utf-8")
        with self.lock:
            standard_id = self.owned_tanks.get(tank)
            rules = self.evolution_catalog.get(standard_id, {})
            level = self.evolution_levels.get(tank, 0) + 1
            requirement = rules.get(str(level))
            if requirement is None or self.warehouse is None or self.balances is None:
                raise ValueError("此坦克无可用的下一阶")
            rule = self.technology_catalog.get("tanks", {}).get(standard_id)
            if rule is None or (self.technology_score(rule, self.technology_changes) or 0) <= 80:
                raise ValueError("科技增幅须超过四星")
            experience, coins, diamonds, alloy, material, count = requirement
            if self.research_exp < experience:
                raise ValueError("研发经验不足")
            balances = tuple(balance - cost for balance, cost in zip(
                self.balances, (coins, diamonds, alloy)))
            if min(balances) < 0:
                raise ValueError("升阶所需货币不足")
            before = self.warehouse_frame()
            consumed = dict(self.warehouse_consumed)
            remaining = count
            for field, wire, record, _ in protobuf_fields(before[4:]):
                if (field, wire) != (2, 2) or required_field(record, 3, 0) != material:
                    continue
                item_id = required_field(record, 1, 2).decode("utf-8")
                used = min(remaining, required_field(record, 4, 0))
                consumed[item_id] = consumed.get(item_id, 0) + used
                remaining -= used
                if not remaining:
                    break
            if remaining:
                raise ValueError("升阶图纸不足")
            previous = self.balances, self.research_exp, self.warehouse_consumed, self.evolution_levels
            self.balances = balances
            self.research_exp -= experience
            self.warehouse_consumed = consumed
            self.evolution_levels = {**self.evolution_levels, tank: level}
            try:
                after = self.warehouse_frame()
                self.save()
            except (OSError, ValueError):
                self.balances, self.research_exp, self.warehouse_consumed, self.evolution_levels = previous
                raise
            self.send_balance_changes(previous[0], send)
            send(frame(21, 107, pb_uint(1, self.research_exp)))
            send_item_pack_changes(before, after, send)
            send(frame(35, 25, pb_bytes(1, tank) + pb_uint(2, level)))
            return dict(tank=tank, level=level)

    def warehouse_transaction(self, sell, pack, item_id, count, send):
        with self.lock:
            if (pack != 0 and not (sell and pack == 1)) or self.warehouse is None:
                raise ValueError("请在仓库内操作")
            if count < 1:
                raise ValueError("请选择道具数量")
            before_warehouse = self.warehouse_frame()
            carried_before = self.carried_pack_frame() if pack == 1 else None
            item = None
            records = (record for field, wire, record, _ in protobuf_fields(before_warehouse[4:])
                       if (field, wire) == (2, 2)) if pack == 0 else self.carried_records()
            for record in records:
                if required_field(record, 1, 2) == item_id:
                    item = required_field(record, 3, 0)
                    available = required_field(record, 4, 0)
                    position = required_field(record, 2, 0)
                    break
            if item is None or count > available:
                raise ValueError("仓库道具数量不足")
            prices = self.warehouse_catalog.get(str(item))
            coins = 0
            rewards = {}
            added_crew = {}
            next_crew = self.crew
            added_tank = None
            expiry = None
            if sell:
                if prices is None or prices[0] <= 0 or self.balances is None:
                    raise ValueError("该道具暂不可出售")
                coins = count * prices[0]
            elif item == BLUEPRINT_BOX:
                rewards[5] = 50 * count
                for _ in range(count):
                    design = random.choice(BLUEPRINT_BOX_PRINTS)
                    rewards[design] = rewards.get(design, 0) + 1
            elif item in TASK_CREW_ITEMS:
                std = TASK_CREW_ITEMS[item]
                if self.crew is None or str(std) not in self.crew_catalog["members"]:
                    raise ValueError("成员资料缺失")
                members = self.crew["members"]
                if len(members) + count > self.crew["capacity"]:
                    raise ValueError("成员栏位不足")
                serial = self.crew["next"]
                for _ in range(count):
                    while "localcrew" + str(serial) in members:
                        serial += 1
                    added_crew["localcrew" + str(serial)] = new_crew_member(std)
                    serial += 1
                next_crew = {**self.crew, "members": {**members, **added_crew}, "next": serial}
            elif item in TASK_TANK_ITEMS or item in TASK_LIMITED_TANK_ITEMS:
                tank = TASK_TANK_ITEMS.get(item, TASK_LIMITED_TANK_ITEMS.get(item))
                model = self.battle_catalog.get("tanks", {}).get(tank)
                if model is None:
                    raise ValueError("该坦克资料缺失")
                owned = tank in self.owned_tanks.values()
                if item in TASK_LIMITED_TANK_ITEMS:
                    if count != 1 or owned:
                        raise ValueError("每次只能兑换一辆尚未拥有的限时坦克")
                    expiry = int(time.time()) + 3 * 86400
                if not owned:
                    added_tank = tank
                duplicates = count - int(added_tank is not None)
                if duplicates:
                    price = self.special_prices.get(tank, 0)
                    purchase = SPECIAL_PURCHASE.get(tank)
                    if price and purchase is not None and purchase[0] == 2:
                        rewards[5] = price * duplicates
                    elif price and (item in GOLDEN_TANK_CARDS or purchase is not None and purchase[0] == 1):
                        rewards[4] = price * duplicates
                    else:
                        rewards[4] = TANK_CARD_FALLBACK_DIAMONDS[model[1]] * duplicates
            elif item in TASK_BOX_CHOICES or item in (9010, 9023, 9045):
                for _ in range(count):
                    if item == 9009:
                        available_tanks = [token for token in TASK_BOX_CHOICES[item]
                                           if TASK_LIMITED_TANK_ITEMS[token] not in self.owned_tanks.values()]
                        if not available_tanks:
                            raise ValueError("已拥有全部可获得的限时坦克")
                        draw = {random.choice(available_tanks): 1}
                    elif item == 9010:
                        draw = {6007: 1, random.choice((6018, 6003, 6016, 6013, 6014, 6015, 6017, 6019, 6020)): 1}
                        if random.randrange(10) == 0:
                            draw[9043] = 1
                    elif item == 9023:
                        draw = {REFINED_FUEL_ITEM: 1, 1102: 1, 1101: 1}
                        bonus = random.choice((2040, 2050, 1050, 6007, 4))
                        draw[bonus] = 10 if bonus == 4 else 1
                    elif item == 9045:
                        draw = {1: 8888}
                        bonus = random.choice((9009, 9043, 4, 5))
                        draw[bonus] = {4: 20, 5: 88}.get(bonus, 1)
                    else:
                        draw = {random.choice(TASK_BOX_CHOICES[item]): 1}
                    for reward, amount in draw.items():
                        rewards[reward] = rewards.get(reward, 0) + amount
            else:
                recipe = WAREHOUSE_BOX_REWARDS.get(item)
                if recipe is None:
                    raise ValueError("该道具暂不能在仓库使用")
                rewards = {reward: amount * count for reward, amount in recipe.items()}
            previous = (self.balances, self.shop_items, self.warehouse_consumed,
                        self.carried_slots, self.carried_spent, self.medals, self.crew,
                        self.purchased_tanks, self.owned_tanks, self.evolution_levels, self.reward_tank_expires)
            balances = tuple(balance + rewards.get(currency, 0) + (coins if currency == 1 else 0)
                             for balance, currency in zip(self.balances, (1, 4, 5)))
            if max(*balances, self.medals + rewards.get(7, 0)) > 2147483647:
                raise ValueError("奖励超出余额上限")
            self.balances = balances
            self.medals += rewards.get(7, 0)
            self.crew = next_crew
            self.shop_items = dict(self.shop_items)
            for reward, amount in rewards.items():
                if reward in (1, 4, 5, 7):
                    continue
                key = str(reward)
                self.shop_items[key] = self.shop_items.get(key, 0) + amount
            if added_tank:
                self.purchased_tanks = self.purchased_tanks | {added_tank}
                self.owned_tanks = {**self.owned_tanks, added_tank: added_tank}
                self.evolution_levels = {**self.evolution_levels, added_tank: 0}
                if expiry is not None:
                    self.reward_tank_expires = {**self.reward_tank_expires, added_tank: expiry}
            instance = item_id.decode("utf-8")
            if pack == 0:
                self.warehouse_consumed = {
                    **self.warehouse_consumed, instance: self.warehouse_consumed.get(instance, 0) + count,
                }
            else:
                self.set_carried_slot(position, item, available - count)
            try:
                warehouse = self.warehouse_frame()
                if added_tank:
                    tank_update = self.tank_list_frame(frame(35, 0, self.purchased_record(added_tank)), include_saved=False)
                self.save()
            except (OSError, ValueError, KeyError):
                (self.balances, self.shop_items, self.warehouse_consumed,
                 self.carried_slots, self.carried_spent, self.medals, self.crew,
                 self.purchased_tanks, self.owned_tanks, self.evolution_levels, self.reward_tank_expires) = previous
                raise
            if rewards.get(7):
                send(frame(21, 119, pb_uint(1, self.medals)))
            send_item_pack_changes(before_warehouse, warehouse, send)
            if carried_before is not None:
                send_item_pack_changes(carried_before, self.carried_pack_frame(), send)
            self.send_balance_changes(previous[0], send)
            if added_crew:
                send(frame(40, 1, encode_crew_members(added_crew)))
            if added_tank:
                send(frame(35, 1, tank_update[4:]))
            if not sell:
                send(gift_reward_frame(rewards or {item: count}))
                if item in WAREHOUSE_FIXED_REWARDS_ONLY:
                    send(pkt_common_message(msg="本地已发放固定奖励"))
            return item

    def exchange_coins(self, pack_id, send):
        index = pack_id - COIN_EXCHANGE_ID_BASE - 1
        if not 0 <= index < len(COIN_EXCHANGES):
            raise ValueError("此兑换档位不可用")
        price, base_coins, bonus_coins = COIN_EXCHANGES[index]
        with self.lock:
            if self.balances is None:
                raise ValueError("余额尚未载入")
            previous = self.balances
            coins, diamonds, alloy = previous
            if diamonds < price:
                raise ValueError("钻石不足")
            updated_coins = coins + base_coins + bonus_coins
            if updated_coins > 2147483647:
                raise ValueError("金币余额已达上限")
            self.balances = (updated_coins, diamonds - price, alloy)
            try:
                self.save()
            except OSError:
                self.balances = previous
                raise
            self.send_balance_changes(previous, send)
            return self.balances

    def supply_request(self, tier):
        with self.lock:
            if not self.supply_enabled or self.balances is None:
                raise ValueError("offline supply unavailable")
            outcome = "status"
            if tier is not None:
                if tier not in SUPPLY_TIERS:
                    raise ValueError("unknown supply tier")
                outcome = "claimed"
                previous = self.balances
                updated = tuple(balance + grant for balance, grant in zip(previous, SUPPLY_TIERS[tier]))
                if max(updated) > 2147483647:
                    raise ValueError("balance limit reached")
                self.balances = updated
                previous_vip = self.vip_recharge
                self.vip_recharge = min(2147483647, self.vip_recharge + int(tier) * 10)
                already_claimed = tier in self.claimed_supplies
                self.claimed_supplies.add(tier)
                try:
                    self.save()
                except OSError:
                    self.balances = previous
                    self.vip_recharge = previous_vip
                    if not already_claimed:
                        self.claimed_supplies.discard(tier)
                    raise
                for client in list(self.supply_clients):
                    try:
                        self.send_balance_changes(previous, lambda packet: client.send(packet, "offline supply"))
                        client.send(self.vip_status(), "VIP progress")
                        self.fuel_status(self.fuel_now(), lambda packet: client.send(packet, "VIP fuel cap"))
                    except OSError:
                        self.supply_clients.discard(client)
            return {"outcome": outcome, "tier": tier, "balances": self.balances,
                    "tiers": SUPPLY_TIERS, "claimed": sorted(self.claimed_supplies, key=int)}

    @staticmethod
    def parked_record(position, tank):
        return pb_uint(1, position) + pb_bytes(2, tank)

    def update_carport(self, request, send):
        with self.lock:
            if not self.carport_prices or self.balances is None:
                raise ValueError("车位功能暂不可用")
            if request[3] == 6:
                if len(self.parked) < self.carports:
                    raise ValueError("请先使用现有空车位")
                if self.carports not in self.carport_prices:
                    raise ValueError("车位已达到上限")
                coins, diamonds = self.carport_prices[self.carports]
                balances = self.balances
                if coins > balances[0] or diamonds > balances[1]:
                    raise ValueError("余额不足，无法购买车位")
                self.balances = balances[0] - coins, balances[1] - diamonds, balances[2]
                self.carports += 1
                try:
                    self.save()
                except OSError:
                    self.carports -= 1
                    self.balances = balances
                    raise
                self.send_balance_changes(balances, send)
                send(frame(35, 11, pb_uint(1, self.carports)))
                return {"capacity": self.carports, "coins": coins, "diamonds": diamonds}

            tank = required_field(request[4:], 1, 2).decode("utf-8")
            position = required_field(request[4:], 2, 0)
            if self.reward_tank_expires.get(tank, math.inf) <= time.time():
                raise ValueError("该限时坦克已到期")
            if tank not in self.owned_tanks:
                raise ValueError("请先取得这辆坦克")
            if position >= self.carports or position > len(self.parked):
                raise ValueError("车位尚未解锁")
            if tank in self.parked.values():
                raise ValueError("这辆坦克已放入车位")
            previous = self.parked.get(position)
            self.parked[position] = tank
            try:
                self.save()
            except OSError:
                if previous is None:
                    del self.parked[position]
                else:
                    self.parked[position] = previous
                raise
            if previous is not None:
                send(frame(35, 5, pb_bytes(1, previous)))
            send(frame(35, 4, pb_bytes(1, self.parked_record(position, tank))))
            return {"position": position, "tank": tank, "previous": previous}

    def buy_or_upgrade_part(self, request, send):
        tank = required_field(request[4:], 1, 2).decode("utf-8")
        part_id = required_field(request[4:], 2, 0)
        key = tank, part_id
        buying = request[3] == 12
        with self.lock:
            ids, price, costs = self.part_rule(tank)
            if self.balances is None or not self.open_slot_count(tank) or part_id not in ids:
                raise ValueError("此配件暂不支持购买或强化")
            level = self.levels.get(key)
            if buying and level is not None:
                raise ValueError("已拥有此配件")
            if not buying and (level is None or not required_field(self.parts[key], 2, 0)):
                raise ValueError("请先购买此配件")
            if not buying and level >= len(costs):
                raise ValueError("配件已达到最高等级")
            coins, alloy, rate = (price, 0, 10000) if buying else costs[level]
            previous = self.balances
            if previous[0] < coins or previous[2] < alloy:
                raise ValueError("金币或合金不足")
            success = buying or random.randrange(10000) < rate
            if buying:
                self.parts[key] = self.new_part_record(part_id)
                self.flags[key] = False
            self.levels[key] = 0 if buying else level + int(success)
            self.balances = previous[0] - coins, previous[1], previous[2] - (alloy if success else 0)
            try:
                self.save()
            except OSError:
                self.balances = previous
                if buying:
                    del self.parts[key], self.flags[key], self.levels[key]
                else:
                    self.levels[key] = level
                raise
            self.send_balance_changes(previous, send)
            send(self.part_frame(key))
            if not success:
                send(pkt_common_message(msg=f"强化失败，已消耗 {coins} 金币，合金和配件等级保持不变"))
            return tank, part_id, self.levels[key], success

    def buy_slot(self, request, send):
        tank = required_field(request[4:], 1, 2).decode("utf-8")
        with self.lock:
            count = self.open_slot_count(tank)
            base, prices = self.slot_rule(tank)
            if not count or not prices or self.balances is None:
                raise ValueError("此车暂不支持购买配件槽")
            if not base <= count < base + len(prices):
                raise ValueError("配件槽已达到上限")
            previous = self.balances
            balances = tuple(balance - cost for balance, cost in zip(previous, prices[count - base]))
            if min(balances) < 0:
                raise ValueError("货币不足，无法解锁配件槽")
            self.balances = balances
            previous_override = self.slots.get(tank)
            self.slots[tank] = count + 1
            try:
                self.save()
            except OSError:
                self.balances = previous
                if previous_override is None:
                    del self.slots[tank]
                else:
                    self.slots[tank] = previous_override
                raise
            self.send_balance_changes(previous, send)
            send(self.slot_frame(tank))
            return tank, count + 1, balances

    def save(self):
        content = {"_settings": self.settings, "_durability": self.durability}
        for (tank, part_id), equipped in self.flags.items():
            content.setdefault(tank, {})[str(part_id)] = equipped
        if self.balances is not None:
            content["_economy"] = {"balances": self.balances, "slots": self.slots}
            levels = {}
            for (tank, part_id), level in self.levels.items():
                levels.setdefault(tank, {})[str(part_id)] = level
            content["_part_levels"] = levels
        if self.reward_tank_expires:
            content["_reward_tank_expires"] = self.reward_tank_expires
        if self.purchased_tanks:
            content["_purchased_tanks"] = sorted(self.purchased_tanks, key=int)
        if self.carport_prices:
            content["_garage"] = {"capacity": self.carports, "parked": self.parked}
        if self.claimed_supplies:
            content["_offline_supply"] = sorted(self.claimed_supplies, key=int)
        if self.shop_bought or self.shop_items:
            content["_gift_shop"] = {"day": self.shop_day, "bought": self.shop_bought,
                                     "items": self.shop_items}
        if self.crew is not None:
            content["_crew"] = self.crew
        if self.warehouse_consumed:
            content["_warehouse_consumed"] = self.warehouse_consumed
        if self.carried_spent:
            content["_carried_spent"] = self.carried_spent
        if self.carried_slots:
            content["_carried_slots"] = self.carried_slots
        if self.technology_changes or self.technology_cooldowns:
            content["_technology"] = {"levels": self.technology_changes,
                                      "cooldowns": self.technology_cooldowns}
        if self.paint_owned or self.paint_equipped:
            content["_paint"] = {"owned": self.paint_owned, "equipped": self.paint_equipped}
        if self.evolution_catalog and (self.research_exp or any(self.evolution_levels.values())):
            content["_evolution"] = {"research_exp": self.research_exp, "levels": {
                tank: level for tank, level in self.evolution_levels.items() if level
            }}
        if self.player_name or self.vip_recharge or self.medals:
            content["_profile"] = {"medals": self.medals, "name": self.player_name, "vip_recharge": self.vip_recharge}
        if self.mailbox:
            content["_mailbox"] = self.mailbox
        if self.vip_daily:
            content["_vip_daily"] = self.vip_daily
        if self.roulette:
            content["_roulette"] = self.roulette
        if self.map_rotation:
            content["_map_rotation"] = self.map_rotation
        if self.encounter_attempts:
            content["_encounter_attempts"] = self.encounter_attempts
        if self.fuel:
            content["_fuel"] = self.fuel
        if self.tasks:
            content["_tasks"] = self.tasks
        pending = self.path.with_suffix(self.path.suffix + ".tmp")
        with pending.open("w", encoding="utf-8") as stream:
            json.dump(content, stream, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, self.path)


def new_crew_member(standard, level=1, *, selected=False):
    innate = CREW_INNATE_SKILLS.get(standard)
    skills = [[0, innate, level, 0]] if innate is not None else []
    return {"std": standard, "exp": 0, "level": level, "selected": selected,
            "slots": len(skills), "skills": skills, "advanced": 0}


def decode_crew_member(record):
    fields = [(field, wire, value) for field, wire, value, _ in protobuf_fields(record)]
    numbers = {field: value for field, wire, value in fields if wire == 0}
    skills = [[required_field(value, index, 0) for index in range(1, 5)]
              for field, wire, value in fields if (field, wire) == (7, 2)]
    return required_field(record, 1, 2).decode("utf-8"), {
        "std": numbers[2], "exp": numbers[3], "level": numbers[4], "selected": bool(numbers[5]),
        "slots": numbers[6], "skills": skills, "advanced": numbers[8],
    }


def encode_crew_skill(skill):
    return b"".join(pb_uint(field, value) for field, value in enumerate(skill, 1))


def encode_crew_members(members):
    encoded = []
    for member_id, member in members.items():
        body = pb_bytes(1, member_id)
        for number, key in enumerate(("std", "exp", "level", "selected", "slots"), 2):
            body += pb_uint(number, member[key])
        body += b"".join(pb_bytes(7, encode_crew_skill(skill)) for skill in member["skills"])
        encoded.append(pb_bytes(1, body + pb_uint(8, member["advanced"])))
    return b"".join(encoded)


def parse_match_tank(whole):
    """从 25/1 整帧里取出 field3 TankID 字符串（TCM_ROOM_MATCH_ENTER.cs 里 IsRequired）。"""
    raw = pb_field_bytes(whole, 3)
    if raw is None:
        return ""
    return raw.decode("utf-8", "replace")


def label_of(ptype, cmd):
    return "%d/%d" % (ptype, cmd)


# ── 握手包（字节与探针 玩家Probe.cs:54-60 的默认值一致）──────────────


def pkt_ready():
    return frame(2, 100)


def pkt_version(version):
    return frame(2, 104, pb_bytes(2, version) + pb_uint(3, 0))


def pkt_svrlist(host, port, server_name, line_name):
    addr = pb_uint(1, 1) + pb_bytes(2, host) + pb_uint(3, port)
    line = (
        pb_uint(1, 1)
        + pb_bytes(2, line_name)
        + pb_uint(3, 3)
        + pb_uint(4, 1)
        + pb_bytes(5, addr)
        + pb_uint(6, 1)
        + pb_uint(7, 1)
    )
    server = pb_uint(1, 1) + pb_bytes(2, server_name) + pb_bytes(3, line)
    return frame(2, 103, pb_bytes(1, server))


def pkt_login_ok(account="1001", key="key1001"):
    # 探针 PKT_LOGINOK = 130002650a043130303112076b657931303031
    # len=0x13 type=2 cmd=101，body: field1="1001" field2="key1001"
    return frame(2, 101, pb_bytes(1, account) + pb_bytes(2, key))


def pkt_room_login_ok():
    return frame(20, 101)


def pkt_room_ready(version):
    return frame(20, 100, pb_bytes(1, "1") + pb_bytes(2, version))


def pkt_room_login2_ok(account, key):
    return frame(20, 103, pb_bytes(1, account) + pb_bytes(2, key))


def pkt_match_wait(waittime=0):
    # 25/100 TSM_ROOM_MATCH_ENTER：field1 waittime（uint，必填）
    return frame(25, 100, pb_uint(1, waittime))


def pkt_match_cancel_ok():
    # 25/101 TSM_ROOM_MATCH_CANCEL：无泛型，空体
    return frame(25, 101)


def pkt_match_start(address, port):
    # 25/102 TSM_ROOM_MATCH_START：field1 address(string) + field2 port(uint)
    return frame(25, 102, pb_bytes(1, address) + pb_uint(2, port))


def pkt_arena_ready():
    # 50/100 SM_ARENA_READY：无泛型、空体。
    # 客户端 ArenaManager.OnArenaLoginMessage case 100 → ProcessLoginArena() → 发 50/1
    return frame(50, 100)


def pkt_arena_loginfail(errmsg="战场登录被拒绝（本地端点测试）"):
    # 50/101 TSM_ARENA_LOGINFAIL：field1 errmsg(string, IsRequired=true)。
    # 客户端 ArenaManager.OnArenaLoginMessage case 101 →
    #   GameUtil.LogError("OnArenaLoginMessage SM_ARENA_LOGINFAIL : " + errmsg)
    # GameUtil 里只有 LogError 真输出到 logcat（Log/LogWarning 都是空函数体），
    # 所以这条报文在真机上的可见证据就是那行 E/Unity 错误日志。
    return frame(50, 101, pb_bytes(1, errmsg))


def pkt_arena_load_ready(index=0, ready=True):
    # 51/105 TSM_ARENA_LOAD_READY：field1 Index(uint) + field2 Ready(bool)。
    # 客户端 ArenaManager 的 51/105 分支 → ArenaPlayerManager.PlayerReady(Index, Ready)
    #   → mAllPlayers[Index].mData.LoadReady = Ready
    #   → GameUtil.Log("----> Remote Tank Ready : " + Index)
    #   → GetArenaPlayerInfo().SetState(Index, Ready ? 1 : 0)
    #   → DepotMessage.SendGameMessage(177, Index)
    # 名册里没有的 Index 会下标越界，所以只能用在 51/101 Heros 里已存在的索引上。
    return frame(51, 105, pb_uint(1, index) + pb_uint(2, 1 if ready else 0))


def arena_load_hero(index=0, hid="1001", name="玩家", online=True, load_ready=True,
                    progress=100, tank_shape_id=3, camp=1, std_tank_id=3,
                    level=3, evolution_level=0):
    """51/101 里 repeated 的 TArenaLoadHero，11 个字段全部 IsRequired。"""
    return (pb_uint(1, index) + pb_bytes(2, hid) + pb_bytes(3, name)
            + pb_uint(4, 1 if online else 0) + pb_uint(5, 1 if load_ready else 0)
            + pb_uint(6, progress) + pb_uint(7, tank_shape_id) + pb_uint(8, camp)
            + pb_uint(9, std_tank_id) + pb_uint(10, level) + pb_uint(11, evolution_level))


def pkt_arena_load_begin(mapid=52, map_name="第一战列", map_mode=1, battle_type=1,
                         sky=0, heros=None, hero_ready=True, hero_progress=100):
    """51/101 TSM_ARENA_LOAD_BEGIN：ArenaManager.cs:762-779 消费，末尾切 scene{mapid:000}。"""
    if heros is None:
        heros = [arena_load_hero(load_ready=hero_ready, progress=hero_progress)]
    body = pb_uint(1, mapid)
    for h in heros:
        body += pb_bytes(2, h)
    body += pb_bytes(3, map_name) + pb_uint(4, map_mode) + pb_uint(5, battle_type) + pb_uint(6, sky)
    return frame(51, 101, body)


def encode_fight_properties(properties, field=1):
    return b"".join(pb_bytes(field, pb_uint(1, prop) + pb_uint(2, value))
                    for prop, value in properties.items())


def encode_report_fields(fields, number=2):
    return b"".join(pb_bytes(number, pb_uint(1, stat) + pb_uint(2, value))
                    for stat, value in fields.items())


def encode_arena_position(position):
    x, height, z = position
    return pb_float(1, x) + pb_float(2, z) + pb_float(3, height)


def pkt_arena_self_hero(hero_index=0, x=0.0, y=0.0, z=0.0, camp=1, summoner_id="1001"):
    """52/110 TSM_ARENA_SELF_HERO：ArenaManager.cs:369-371 SetSelfIndex。"""
    pos = pb_float(1, x) + pb_float(2, y) + pb_float(3, z)
    return frame(52, 110, pb_uint(1, hero_index) + pb_bytes(2, pos)
                 + pb_uint(3, camp) + pb_bytes(4, summoner_id))


def pkt_arena_appear(index=0, camp=1, name="玩家", shape_id=10003, std_tank_id=3,
                     hp=300, x=0.0, y=0.0, z=0.0, orientation=0.0,
                     coating_id=0, decals_id=0, vip_level=0, slot_count=0, stars=0, parts=(), properties=None):
    """52/111 TSM_ARENA_APPEAR：名册里已登记的 Index，客户端才会在 CreateRemotePlayer 建控制器。

    必须晚于 51/101（ArenaManager.cs:766-771 AddPlayers 登记名册）与 52/110
    （ArenaPlayerManager.cs:264-272 SetSelfIndex 定下 mPlayerIndex），
    否则 :544 走远控分支，我方 ArenaPlayerController 与 ArenaAudioController 都不建。
    shape_id 是模型 ID（资源路径 tanks/<id>/<id>），不是车 ID：3 号车 T2 的模型 ID 是 10003
    （TankList 第 7 列 m_TankModelId）。std_tank_id 才是车 ID / 表 key，保持 3。
    19 个必填字段全给值；props 里 id=0 的体积值就是 CreateRemotePlayer 取当前血量用的。
    """
    pos = pb_float(1, x) + pb_float(2, y) + pb_float(3, z)
    rank = pb_uint(1, 0) + pb_uint(2, 0)
    props = encode_fight_properties(properties or {0: hp}, field=9)
    body = (pb_uint(1, index) + pb_uint(2, camp) + pb_bytes(3, name)
            + pb_uint(4, shape_id) + pb_uint(5, coating_id) + pb_uint(6, decals_id)
            + pb_bytes(7, pos) + pb_float(8, orientation) + props
            + pb_uint(10, 0) + pb_uint(11, hp) + pb_uint(13, std_tank_id)
            + pb_uint(14, stars) + pb_uint(15, vip_level) + pb_bytes(16, name)
            + b"".join(pb_bytes(17, pb_uint(1, part) + pb_uint(2, level)) for part, level in parts)
            + pb_bytes(18, rank) + pb_uint(19, slot_count))
    return frame(52, 111, body)


def pkt_common_message(msg_type=1, msg=""):
    """254/0 TSM_COMMON_MESSAGE：MsgType、Msg 两个字段都必填。

    MsgType=1（Msg_Task_Aim）走 UIInformation.CommonMsg 的 else，落到 Location_1
    普通提示区，显示时长固定 MsgType.Default_Time=3 秒，与报文里的时间字段无关。
    """
    return frame(254, 0, pb_uint(1, msg_type) + pb_bytes(2, msg))


def pkt_offline_supply_catalog():
    packs = []
    for icon, (price, coins, bonus) in enumerate(COIN_EXCHANGES, 1):
        pack = (pb_uint(1, COIN_EXCHANGE_ID_BASE + icon) + pb_bytes(2, f"{coins}金币")
                + pb_uint(3, price) + pb_uint(4, icon))
        pack += pb_bytes(5, pb_uint(1, 0) + pb_uint(2, coins))
        if bonus:
            pack += pb_bytes(5, pb_uint(1, 0) + pb_uint(2, bonus))
        packs.append(pb_bytes(1, pack))
    for icon, (tier, (coins, diamonds, _)) in enumerate(SUPPLY_TIERS.items(), 1):
        coin_label = f"{coins / 10000:g}万" if coins >= 10000 else str(coins)
        name = f"{diamonds}钻/{coin_label}金"
        pack = (pb_uint(1, SUPPLY_PACK_ID_BASE + int(tier)) + pb_bytes(2, name)
                + pb_uint(3, 0) + pb_uint(4, icon + 7))
        packs.append(pb_bytes(1, pack))
    # The native table sorts the generated names Item0, Item1, Item10, … as text.
    wire_order = [b""] * len(packs)
    for index, pack in zip(sorted(range(len(packs)), key=str), packs):
        wire_order[index] = pack
    return frame(36, 2, b"".join(wire_order))


def gift_shop_pages():
    pages = []
    currency_pages = {1: 3, 2: 2, 3: 4}
    for page in range(1, 5):
        items = (sku for sku, entry in GIFT_SHOP.items() if page in (1, currency_pages[entry[3]]))
        pages.append(pb_bytes(1, pb_uint(1, page) + b"".join(pb_uint(2, item) for item in items)))
    return frame(69, 5, b"".join(pages))


def gift_reward_frame(rewards):
    return frame(69, 4, b"".join(pb_bytes(1, pb_uint(1, item) + pb_uint(2, count))
                                for item, count in rewards.items()))


def send_item_pack_changes(before, after, send):
    def records(packet):
        return {required_field(record, 1, 2): record
                for field, wire, record, _ in protobuf_fields(packet[4:])
                if (field, wire) == (2, 2)}

    old, new = records(before), records(after)
    pack = pb_uint(1, required_field(after[4:], 1, 0))
    for item_id, record in old.items():
        if item_id not in new:
            send(frame(39, 3, pack + pb_bytes(2, item_id)))
        elif new[item_id] != record:
            count = required_field(new[item_id], 4, 0)
            send(frame(39, 4, pack + pb_bytes(2, item_id) + pb_uint(4, count)))
    for item_id, record in new.items():
        if item_id not in old:
            send(frame(39, 2, pack + pb_bytes(2, record)))


def pkt_common_timing(msg_id=4, msg="", time_count=5):
    """254/1 TSM_COMMON_TIMING：ID、Msg、TimeCount 三个字段。

    与 254/2 走同一个 DispatcherByID，差别在 CountTiming 传 isAdd=True、没有
    TimeTotal。ID=4（Msg_Wait_Time）时与 254/2 同一条路，靠 Msg 里的 (TIME)
    命中 OnShow 的特别分支。
    """
    return frame(254, 1, pb_uint(1, msg_id) + pb_bytes(2, msg) + pb_uint(3, time_count))


def pkt_common_countdown(camp_id=7, msg="", time_count=50, time_total=100):
    """254/2 TSM_COMMON_COUNTDOWN：ID、Msg、TimeCount、TimeTotal 四个字段都必填。

    客户端把它交给占旗条：场上还没有这个阵营的记录时按 Begin 从 0 起算（TimeCount
    被忽略），已经有记录时按 (TimeTotal - TimeCount) / TimeTotal 接着走。Msg 空串
    也要落成 12 00，少了它算是缺必填字段。
    """
    return frame(254, 2, pb_uint(1, camp_id) + pb_bytes(2, msg)
                 + pb_uint(3, time_count) + pb_uint(4, time_total))


def pkt_common_cancel(camp_id=7):
    """254/3 TSM_COMMON_CANCEL：只有 ID。它把占旗条收起来，不动客户端里的占领状态。"""
    return frame(254, 3, pb_uint(1, camp_id))


class PracticeCapture:
    def __init__(self):
        self.elapsed = [0.0, 0.0]
        self.last_update = None
        self.active = None
        self.displayed = None
        self.winner = None

    def update(self, now, friendly_inside, enemy_inside, send):
        if self.winner is not None:
            return self.winner
        if not friendly_inside and not enemy_inside:
            if self.displayed is not None:
                send(pkt_common_cancel(6 + self.displayed), "Practice capture reset: empty zone")
            self.elapsed = [0.0, 0.0]
            self.active = self.displayed = None
            self.last_update = now
            return None
        if self.active is not None:
            self.elapsed[self.active] += now - self.last_update
            if self.elapsed[self.active] >= PRACTICE_CAPTURE_SECONDS:
                self.winner = self.active
                return self.winner
        self.last_update = now
        active = None if friendly_inside == enemy_inside else int(enemy_inside)
        if active == self.active:
            return None
        self.active = active
        if active is None:
            if self.displayed is not None:
                send(frame(254, 5, pb_uint(1, 6 + self.displayed)), "Practice capture contested")
            return None
        if self.displayed is not None and self.displayed != active:
            send(pkt_common_cancel(6 + self.displayed), "Practice capture side changed")
        self.displayed = active
        remaining = max(1, math.ceil(PRACTICE_CAPTURE_SECONDS - self.elapsed[active]))
        send(pkt_common_countdown(6 + active, "", remaining, PRACTICE_CAPTURE_SECONDS),
             "Practice capture countdown")
        return None

    def close(self, send):
        if self.displayed is not None:
            send(pkt_common_cancel(6 + self.displayed), "Practice capture closed")


# ── 记录器 ────────────────────────────────────────────────────────────


# ── depot 包表（从探针 PKT_* 常量抽出，来源见 json 的 source 字段）──


def default_depot_path():
    folder = Path(__file__).resolve().parent
    return str(next((folder / name for name in ("最小握手端点_depot包.json", "depot.json", "depot-t2-parts.json")
                     if (folder / name).exists()), folder / "depot.json"))


def load_depot(path):
    """读包表，返回 [(delay_s, packet_bytes), ...]；逐帧核帧头 len。"""
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    out = []
    for st in doc["stages"]:
        pkt = bytes.fromhex(st["hex"])
        ln = pkt[0] | (pkt[1] << 8)
        if ln != len(pkt):
            raise ValueError("%s 帧头 len=%d 与实际 %d 不符" % (st["name"], ln, len(pkt)))
        out.append((st["delay_ms"] / 1000.0, pkt))
    return out


def depot_plan(all_stages, mode):
    """none 空 / summoner 只第一帧 / full 全序列。"""
    if mode == "none":
        return []
    if mode == "summoner":
        return list(all_stages[:1])
    return list(all_stages)


def parse_camp_seq(text):
    """把 --camp-seq 的文本拆成 [(延时秒, 子命令, 阵营 ID, TimeCount, TimeTotal)]。

    写法 "18:2:7:50:100;24:3:7;27:2:7:50:100"：分号隔开每一条，冒号依次是
    延时秒:254 的子命令:阵营 ID[:TimeCount:TimeTotal]。254/3 只带 ID，后两段省略。
    延时相对 51/101 发出那一刻，取证时按同一个时基对表。
    """
    steps = []
    for chunk in (text or "").split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(":")
        if len(parts) < 3:
            raise ValueError("--camp-seq 每条至少要 延时:命令:参数，收到 %r" % chunk)
        delay = float(parts[0])
        cmd = int(parts[1])
        if cmd == 0:
            steps.append((delay, 0, int(parts[2]), 0, 0, ":".join(parts[3:])))
        elif cmd == 1:
            if len(parts) < 4:
                raise ValueError("--camp-seq 的 254/1 要给出 TimeCount，收到 %r" % chunk)
            steps.append((delay, 1, int(parts[2]), int(parts[3]), 0, ":".join(parts[4:])))
        elif cmd == 2:
            if len(parts) < 5:
                raise ValueError("--camp-seq 的 254/2 要给出 TimeCount 与 TimeTotal，收到 %r" % chunk)
            tt = int(parts[4])
            if tt <= 0:
                raise ValueError("--camp-seq 的 254/2 要给出正的 TimeTotal，收到 %r" % chunk)
            steps.append((delay, 2, int(parts[2]), int(parts[3]), tt, ":".join(parts[5:])))
        elif cmd == 3:
            steps.append((delay, 3, int(parts[2]), 0, 0, ""))
        else:
            raise ValueError("--camp-seq 只认 254 的 0/1/2/3 子命令，收到 cmd=%d" % cmd)
    return steps


class Recorder:
    def __init__(self, path, *, log_heartbeat=True):
        # 'x'：文件已存在就失败，逼着每次换文件名，别把两次实验混进一份
        self.fh = open(path, "x", encoding="utf-8", newline="\n")
        self.lock = threading.Lock()
        self.packets = 0
        self.accepts = 0
        self.log_heartbeat = log_heartbeat

    def write(self, **ev):
        if (not self.log_heartbeat and ev["event"] in ("recv", "send")
                and ev.get("type") == 0 and ev.get("cmd") == 2):
            return
        ev["utc"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        line = json.dumps(ev, ensure_ascii=False)
        with self.lock:
            self.fh.write(line + "\n")
            self.fh.flush()
        self.echo(ev)

    def echo(self, ev):
        kind = ev.get("event", "?")
        t = ev["utc"][11:23]
        if kind == "recv":
            print("[%s] RECV %-5s %-7s len=%-5d hex=%s"
                  % (t, ev["port"], label_of(ev["type"], ev["cmd"]), ev["len"], ev["hex"][:64]))
        elif kind == "send":
            print("[%s] SEND %-5s %-7s len=%-5d %s"
                  % (t, ev["port"], label_of(ev["type"], ev["cmd"]), ev["len"], ev.get("note", "")))
        elif kind == "accept":
            print("[%s] ACCEPT %-5s from %s" % (t, ev["port"], ev["peer"]))
        elif kind == "close":
            print("[%s] CLOSE %-5s total=%d packets=%d" % (t, ev["port"], ev["bytes"], ev["packets"]))
        elif kind == "error":
            print("[%s] ERROR %-5s %s" % (t, ev.get("port", "-"), ev["message"]))
        elif kind == "finished":
            print("[%s] FINISHED accepts=%d packets=%d" % (t, ev["accepts"], ev["packets"]))
        else:
            print("[%s] %s %s" % (t, kind.upper(), ev))

    def close(self):
        with self.lock:
            self.fh.close()


class Conn:
    """一条连接上的发送与收包记账。"""

    def __init__(self, sock, port, base, peer, rec, advertise=None,
                 depot=None, depot_speed=1.0, match_start=None, arena=None,
                 ready_probe=None, arena_login_fail=None, camp_seq=None,
                 arena_end=None, match_start_repeat=False, arena_end_used=None, arena_end_repeat=False,
                 arena_appear=0.0, parts_state=None):
        self.sock = sock
        self.send_lock = threading.Lock()
        self.port = port
        self.base = base
        self.peer = peer
        self.rec = rec
        self.advertise = advertise       # (host, port) 写进 SVRLIST 的区服地址
        self.last_sent = None
        self.nbytes = 0
        self.npackets = 0
        self.handshake_done = False   # 本连接上 SVRLIST 是否已发出
        self.post_handshake = 0       # 握手之后的第几个上行包（从这个数能看出谁在回应谁）
        self.depot = depot or []      # [(delay_s, packet)]，收到 20/1 后才推
        self.depot_speed = depot_speed if depot_speed > 0 else 1.0
        self.depot_done = False       # 一条连接只推一次
        self.depot_ready = False
        self.roulette_tier = None
        self.roulette_prizes = None
        self.parts_state = parts_state
        self.match_start = match_start  # (host, port, delay_s)：收到 25/1 后 delay 秒发 25/102
        self.encounter_offer = None
        self.match_start_done = False   # 一条连接只发一次
        self.match_return_pending = False
        self.pending_durability = None
        self.pending_battle_report = None
        self.match_token = None
        self.match_lock = threading.Lock()
        self.arena = arena            # (mode, mapid, self_hero_delay_s)：收到 50/1 之后推 51/101
        self.arena_done = False       # 一条连接只推一次
        self.ready_probe = ready_probe  # (index, gap_s, between_s)：收到 51/1 后推 51/105 false→true
        self.ready_probe_done = False   # 一条连接只推一次
        self.arena_login_fail = arena_login_fail  # 非空则收到 50/1 后改发 50/101，不推 51/101
        self.camp_seq = camp_seq          # [(延时, 子命令, 阵营 ID, TimeCount, TimeTotal)]
        self.camp_seq_done = False        # 一条连接只跑一次
        self.arena_end = arena_end
        self.arena_end_used = arena_end_used   # 进程级 Event：arena-end 只对第一条战场连接生效        # (52/100 秒, 52/101 秒)，同样相对 camp_t0
        self.arena_end_done = False       # 一条连接只跑一次（C06）
        self.arena_end_repeat = arena_end_repeat  # True 则每条战场连接各发一次 arena-end（同进程第二局用）
        self.match_start_repeat = match_start_repeat  # True 则每次 25/1 都回 25/102（第二局用）
        self.arena_appear = arena_appear  # 秒数：51/101 之后多少秒补发 52/111 APPEAR；0/None = 不发
        self.arena_appear_done = False    # 一条连接只发一次
        self.map_width = 250
        self.map_rule = "capture"
        self.capture_team_size = 2
        self.map_name = "第一战列"
        self.map_mode = 1
        self.camps = (1, 2)
        self.player_camp = 1
        self.bio_hits = {}
        self.bio_next_shot = {}
        self.bio_forms = {}
        self.flag_center, self.flag_radius = PRACTICE_CAPTURE_CENTER, PRACTICE_CAPTURE_RADIUS
        self.map_sites = None
        self.drop_pairs = PRACTICE_DROP_PAIRS
        self.practice_spawn = None
        self.practice_target_position = None
        self.practice_spawn_yaw = 0.0
        if port == base + 2 and arena and arena[0] == "full" and arena[1] in (50, 52, 83) and arena_appear:
            side = random.randrange(2)
            self.practice_spawn = PRACTICE_SPAWNS_052[side]
            self.practice_target_position = PRACTICE_SPAWNS_052[1 - side]
            self.practice_spawn_yaw = practice_spawn_yaw(self.practice_spawn)
        self.self_hero_sent = threading.Event()
        self.self_appear_sent = threading.Event()
        self.arena_client_ready = threading.Event()
        self.arena_loadout = None
        self.arena_active = threading.Event()
        self.practice_finished = threading.Event()
        self.connection_closed = threading.Event()
        self.practice_capture = PracticeCapture() if self.practice_spawn else None
        self.practice_battle_deadline = None
        self.practice_flag_threshold = None
        self.practice_flag_rush_camp = None
        self.practice_bots = {}
        self.practice_last_death = {}
        self.practice_killer_index = None
        self.practice_engagements = {}
        self.close_duels = {}
        self.team_contacts = {}
        self.patrol_loops = {}
        self.practice_view_hidden = {}
        self.practice_last_spotted = {}
        self.practice_crew_effects = {}
        self.practice_crew_ready = {}
        self.practice_crew_heals = []
        self.practice_geometry = None
        self.practice_projectiles = []
        self.practice_burns = []
        self.practice_engine_fires = []
        self.practice_mines = []
        self.practice_mine_serial = 200
        self.practice_player_effects = {}
        self.arena_special_shots = set()
        self.practice_artillery_pending = {}
        self.practice_artillery_events = set()
        self.practice_pending_artillery_hit = None
        self.last_special_shot = float("-inf")
        self.practice_pending_hit = None
        self.practice_pending_flame_hit = None
        self.practice_hit_lock = threading.Lock()
        self.practice_player_position = self.practice_spawn
        self.practice_player_yaw = self.practice_spawn_yaw
        self.practice_invincible_until = 0.0
        self.practice_player_hp = 0
        self.practice_repair_started = None
        self.practice_repair_ticks = 0
        self.practice_tool_ready_at = {}
        self.last_tool_use = float("-inf")
        self.practice_deaths = 0
        self.practice_shots = self.practice_hits = 0
        self.practice_settled = False
        self.practice_respawn_at = None
        self.practice_player_damage = {}
        self.practice_hero_buffs = {}
        self.practice_buff_serial = 0
        self.practice_damage_done = 0
        self.practice_damage_taken = 0
        self.practice_kills = 0
        self.practice_room = None
        self.practice_drop_lands = None
        self.practice_drop_site = None
        self.practice_drop_count = 0
        self.drop_candidates = {}
        self.drop_runners = {}
        self.practice_drop_claimed = False
        self.flame_energy = 0
        self.flame_next_restore = None
        self.flame_last_tick = None
        self.magazine_rounds = 0
        self.magazine_reload_at = None
        self.magazine_reload_started_at = None
        self.magazine_last_tick = None
        self.camp_t0 = None               # 51/101 发出那一刻，camp_seq 的时基

    def send(self, packet, note=""):
        try:
            with self.send_lock:
                self.sock.sendall(packet)
        except OSError as e:
            self.rec.write(event="error", port=self.port, message="send failed: %s" % e)
            raise
        self.last_sent = label_of(packet[2], packet[3])
        if packet[2] == 2 and packet[3] == 103:
            self.handshake_done = True
        self.rec.write(
            event="send",
            port=self.port,
            type=packet[2],
            cmd=packet[3],
            len=len(packet),
            hex=packet.hex(),
            note=note,
        )

    def push_depot(self):
        """按包表推 depot。第 1 帧的等待相对客户端发 20/1 那一刻。

        探针原速是 3000/400/300/200/300/200/200/400/300/400 ms，累计 5.7 秒、14 帧 3651 字节。
        depot_speed 只缩延时，不改顺序、不改字节 —— 它在记录里作为参数写明，便于回溯。
        """
        started = time.time()
        try:
            supply_enabled = self.parts_state is not None and self.parts_state.supply_enabled
            if supply_enabled:
                with self.parts_state.lock:
                    balances_at_start = self.parts_state.balances
            if self.parts_state is not None and not any(
                    packet[2:4] == bytes((35, 12)) for _, packet in self.depot):
                # The paint panel reads the inventory as soon as the garage opens.
                with self.parts_state.lock:
                    self.send(self.parts_state.paint_inventory_frame(), "ornament inventory")
            for i, (delay, packet) in enumerate(self.depot):
                time.sleep(max(0.0, delay / self.depot_speed))
                note = "depot[%d/%d] %s" % (i + 1, len(self.depot), label_of(packet[2], packet[3]))
                if self.parts_state is not None:
                    self.parts_state.send_snapshot_frame(packet, lambda update: self.send(update, note))
                else:
                    self.send(packet, note=note)
            if supply_enabled:
                with self.parts_state.lock:
                    if self.sock.fileno() != -1:
                        self.parts_state.send_balance_changes(
                            balances_at_start, lambda packet: self.send(packet, "offline supply catch-up"))
                        self.parts_state.supply_clients.add(self)
                self.send(pkt_offline_supply_catalog(), "offline supply catalog")
            if self.parts_state is not None and self.parts_state.warehouse is not None:
                with self.parts_state.lock:
                    self.send(gift_shop_pages(), "gift shop pages")
                    self.send(self.parts_state.gift_shop_frame(), "gift shop catalog")
                    self.send(self.parts_state.ammo_shop_frame(), "Garage ammo shop")
            if self.parts_state is not None and self.parts_state.crew is not None:
                with self.parts_state.lock:
                    self.parts_state.crew_recruit_status(lambda packet: self.send(packet, "crew recruit status"))
            if self.parts_state is not None and self.parts_state.technology:
                with self.parts_state.lock:
                    self.send(self.parts_state.technology_cooldown_frame(int(time.time())),
                              "technology cooldown snapshot")
            if self.parts_state is not None:
                with self.parts_state.lock:
                    fuel = self.parts_state.fuel_now()
                    if fuel != self.parts_state.fuel:
                        self.parts_state.save_fuel(fuel, self.parts_state.balances)
                    self.parts_state.fuel_status(fuel, lambda packet: self.send(packet, "fuel stock"))
                    self.send(self.parts_state.vip_catalog_frame(), "VIP catalog")
                    self.send(self.parts_state.vip_status(), "VIP progress")
                    try:
                        self.parts_state.ensure_vip_mail()
                    except OSError as exc:
                        self.rec.write(event="vip_mail_error", message=str(exc))
                    self.send(self.parts_state.mailbox_page(), "mailbox snapshot")
                    self.parts_state.open_roulette_module(lambda packet: self.send(packet, "roulette init"))
            if self.parts_state is not None:
                self.send(self.parts_state.settings_frame(), "Garage settings")
            if self.parts_state is not None:
                self.send(self.parts_state.task_list_frame(), "Garage task snapshot")
            self.depot_ready = True
            if self.parts_state is not None:
                threading.Thread(target=self.watch_vip_mail, daemon=True).start()
            self.rec.write(event="depot_done", port=self.port, stages=len(self.depot),
                           seconds=round(time.time() - started, 3))
        except Exception as e:
            self.rec.write(event="error", port=self.port,
                           message="depot push aborted: %s: %s" % (type(e).__name__, e))

    def watch_vip_mail(self):
        while not self.connection_closed.wait(1):
            try:
                with self.parts_state.lock:
                    if self.parts_state.ensure_vip_mail():
                        self.send(self.parts_state.mailbox_page(), "Daily VIP mail")
            except OSError as exc:
                self.rec.write(event="vip_mail_error", message=str(exc))
                if self.connection_closed.wait(30):
                    return

    def send_encounter_status(self):
        _, _, self.encounter_offer = self.parts_state.encounter_quota()
        self.send(self.parts_state.encounter_status(), "Encounter quota")

    def request_encounter(self, cmd, body):
        with self.match_lock, self.parts_state.lock:
            if cmd == 1:
                self.send_encounter_status()
                return
            try:
                kind = required_field(body, 2, 0)
                if kind not in (1, 2):
                    raise ValueError("无效的遭遇战请求")
                pending = self.parts_state.fuel_admission
                if self.match_token is not None or (pending is not None and pending[1] > time.monotonic()):
                    return
                price = self.parts_state.encounter_price()
                if price != self.encounter_offer:
                    raise ValueError("遭遇战费用已更新，请重新确认")
                if kind == 2:
                    previous = self.parts_state.balances
                    research = self.parts_state.use_encounter_attempt(price, sweep=True)
                    self.parts_state.send_balance_changes(previous, self.send)
                    self.send_encounter_status()
                    rewards = {1: ENCOUNTER_SWEEP_COINS}
                    if research:
                        rewards[3] = research
                    else:
                        self.parts_state.send_military_profile(self.send)
                    self.parts_state.send_task_reward(rewards, self.send)
                    return
                if self.match_start is None:
                    raise ValueError("遭遇战暂不可用")
                tank = required_field(body, 1, 2).decode("utf-8")
                loadout = self.parts_state.battle_loadout(tank)
                loadout.update(requested_mode=ENCOUNTER_ENTRY, encounter_price=price)
                self.match_token = object()
                threading.Thread(target=self.push_match_start, args=(self.match_token, loadout),
                                 daemon=True).start()
            except (OSError, ValueError) as exc:
                self.send_encounter_status()
                self.send(pkt_common_message(msg=str(exc)), "Encounter rejected")

    def push_match_start(self, token, loadout):
        """收到 25/1 之后 delay 秒发 25/102，告诉客户端战场地址。

        C01-02 要的是「不发 25/102」，所以 delay 为 None 时不推；C02-01 才把它指到 base+2。
        """
        host, port, delay = self.match_start
        try:
            if delay > 0:
                time.sleep(delay)
            with self.match_lock:
                if self.match_token is not token:
                    return
                self.match_token = None
                if self.parts_state is not None:
                    with self.parts_state.lock:
                        self.parts_state.fuel_admission = (self, time.monotonic() + 120, loadout)
                        try:
                            if loadout is not None and "encounter_price" not in loadout:
                                # The active matching controls still exist here; they may be inactive after loading the garage.
                                self.send(pkt_match_cancel_ok(), "Close matching controls before battle")
                            self.send(pkt_match_start(host, port), "MATCHSTART")
                        except OSError:
                            self.parts_state.fuel_admission = None
                            raise
                else:
                    self.send(pkt_match_start(host, port), "MATCHSTART")
        except Exception as e:
            self.rec.write(event="error", port=self.port,
                           message="match_start aborted: %s: %s" % (type(e).__name__, e))

    def push_self_hero(self):
        delay = self.arena[2] if self.arena else 0.0
        mapid = self.arena[1] if self.arena else 52
        try:
            if delay > 0:
                time.sleep(delay)
            x, height, z = self.practice_spawn or (0.0, 0.0, 0.0)
            self.send(pkt_arena_self_hero(0, x, z, height, 1, "1001"),
                      note="SELFHERO after 51/101 mapid=%d" % mapid)
            self.self_hero_sent.set()
        except Exception as ex:
            self.rec.write(event="note", port=self.port,
                           message="self_hero aborted: %s: %s" % (type(ex).__name__, ex))

    def push_arena_appear(self):
        delay = self.arena_appear
        mapid = self.arena[1] if self.arena else 52
        loadout = self.arena_loadout
        try:
            if delay and delay > 0:
                time.sleep(delay)
            if not self.self_hero_sent.wait(timeout=15):
                self.rec.write(event="note", port=self.port, message="APPEAR skipped: SELF_HERO missing")
                return
            if self.arena_appear_done:
                return
            self.arena_appear_done = True
            x, height, z = self.practice_spawn or (0.0, 0.0, 0.0)
            if loadout is None:
                self.send(pkt_arena_appear(x=x, y=z, z=height), note="Diagnostic APPEAR")
            else:
                self.send(pkt_arena_appear(name=loadout["name"], shape_id=loadout["shape"],
                                           std_tank_id=loadout["standard"], hp=loadout["prop"][0],
                                           x=x, y=z, z=height,
                                           orientation=(self.practice_spawn_yaw + PRACTICE_SPAWN_ROOT_OFFSET) % 360,
                                           coating_id=loadout["paint"],
                                           vip_level=loadout["vip"], slot_count=loadout["slots"],
                                           stars=loadout["stars"], parts=loadout["parts"]),
                          note="APPEAR with garage loadout")
                if loadout["standard"] == 723 and loadout["flame"]:
                    # The legacy client's flame collider needs a finite length. Cover the map.
                    map_reach = (math.ceil(math.hypot(self.map_width, self.map_width)) + 5) * 100
                    properties = encode_fight_properties({**loadout["prop"], 40: map_reach})
                else:
                    properties = encode_fight_properties(loadout["prop"])
                # SM_ITEM_LIST initializes the normal fire button before the reload property updates it.
                self.send(frame(56, 1, b"".join(pb_bytes(1, item) for item in loadout["items"])),
                          note="Equipped consumable slots")
                self.send(frame(53, 1, properties), note="Garage combat properties")
                self.send(frame(54, 1, loadout["crew"]), note="Selected crew")
                if loadout["flame"]:
                    self.flame_energy = loadout["flame"][0]
                if loadout["magazine"]:
                    self.magazine_rounds = loadout["magazine"][0]
                    self.send_magazine_count("initial")
                if self.practice_spawn:
                    self.practice_player_hp = loadout["prop"][0]
                    self.rec.write(event="practice_setup", port=self.port, aim_seconds=loadout["aim_seconds"],
                                   view_distance=loadout["prop"][36] / 100, track_rate=loadout["prop"][16],
                                   gun_rate=loadout["prop"][14], spawn=self.practice_spawn,
                                   enemy_spawn=self.practice_target_position)
                    for bot in self.practice_bots.values():
                        if bot.camp == 1:
                            self.send_bot_appear(bot)
            self.self_appear_sent.set()
        except Exception as ex:
            self.rec.write(event="note", port=self.port,
                           message="arena_appear aborted: %s: %s" % (type(ex).__name__, ex))

    def push_ready_probe(self):
        """收到 51/1 之后，对 51/101 名册里已有的 Index 依次切 Ready=false / true。

        C02-02 要的是「只改已有索引的 Ready 状态」：false 那一发在画面上通常看不出变化
        （LoadingUIUpdate 的 177 分支只有「未准备→准备」），所以证据看 logcat 的
        "----> Remote Tank Ready : 0" 两行与加载条颜色。
        """
        index, gap, between = self.ready_probe
        try:
            if gap > 0:
                time.sleep(gap)
            self.send(pkt_arena_load_ready(index, False),
                      note="LOADREADY Index=%d Ready=false after 51/1" % index)
            if between > 0:
                time.sleep(between)
            self.send(pkt_arena_load_ready(index, True),
                      note="LOADREADY Index=%d Ready=true after 51/1" % index)
        except Exception as ex:
            self.rec.write(event="note", port=self.port,
                           message="ready_probe aborted: %s: %s" % (type(ex).__name__, ex))

    def push_camp_seq(self):
        """按 camp_seq 定时发 254 的 0/1/2/3 四条子命令（C02-04–06 与 C05-04 外部端点版）。

        延时相对 51/101 那一刻（self.camp_t0），每条记录都带 since_loadbegin，
        截图按同一时基对表：设备本地时间 = UTC+8。
        """
        total = len(self.camp_seq)
        try:
            for i, (delay, cmd, arg, tc, tt, msg) in enumerate(self.camp_seq):
                wait = self.camp_t0 + delay - time.time()
                if wait > 0:
                    time.sleep(wait)
                since = time.time() - self.camp_t0
                text = (msg or "").replace("{br}", "\n")
                if cmd == 0:
                    self.send(pkt_common_message(arg, text),
                              note="MESSAGE[%d/%d] msgtype=%d msg=%r since_loadbegin=%.2fs"
                                   % (i + 1, total, arg, text, since))
                elif cmd == 1:
                    self.send(pkt_common_timing(arg, text, tc),
                              note="TIMING[%d/%d] id=%d tc=%d msg=%r since_loadbegin=%.2fs"
                                   % (i + 1, total, arg, tc, text, since))
                elif cmd == 2:
                    self.send(pkt_common_countdown(arg, text, tc, tt),
                              note="COUNTDOWN[%d/%d] id=%d tc=%d tt=%d msg=%r since_loadbegin=%.2fs"
                                   % (i + 1, total, arg, tc, tt, text, since))
                else:
                    self.send(pkt_common_cancel(arg),
                              note="CANCEL[%d/%d] id=%d since_loadbegin=%.2fs"
                                   % (i + 1, total, arg, since))
            self.rec.write(event="note", port=self.port,
                           message="camp_seq 发完 %d 条" % total)
        except Exception as ex:
            self.rec.write(event="note", port=self.port,
                           message="camp_seq aborted: %s: %s" % (type(ex).__name__, ex))

    def push_arena_end(self):
        """按 arena_end 定时发 52/100 SM_ARENA_START 与 52/101 SM_ARENA_GOROOM（C06）。

        两个都是空包，缺一不可：100 让 ArenaPlayerManager.GameStart() 把 sGameStart
        置 true，101 才走得进 GameEnd()（否则 ArenaPlayerManager.cs:698 的 guard
        直接 return）。101 之后客户端自己 CloseConnection(Send_Arena)，这条战场连接
        会在 jsonl 里落一条 close —— 那就是「旧连接停止发送」的直接证据。
        延时同样相对 51/101 那一刻（self.camp_t0），记录带 since_loadbegin。
        """
        if self.arena_end_used is not None and not self.arena_end_repeat:
            if self.arena_end_used.is_set():
                self.rec.write(event="note", port=self.port,
                               message="arena_end 已在本进程第一局用过，本条连接跳过")
                return
            self.arena_end_used.set()
        t_start, t_end = self.arena_end
        duration = None
        practice_started = False
        try:
            if t_start is None:
                self.rec.write(event="note", port=self.port,
                               message="arena_end 单段：只发 52/101，不发 52/100")
            else:
                wait = self.camp_t0 + t_start - time.time()
                if wait > 0:
                    time.sleep(wait)
                if self.practice_spawn:
                    ready_by = time.monotonic() + 20
                    for event in (self.self_appear_sent, self.arena_client_ready):
                        if not event.wait(timeout=max(0, ready_by - time.monotonic())):
                            self.rec.write(event="note", port=self.port,
                                           message="Practice start skipped: APPEAR or client-ready missing")
                            return
                since = time.time() - self.camp_t0
                self.send(frame(52, 100, b""),
                          note="ARENASTART since_loadbegin=%.2fs" % since)
                if self.practice_spawn:
                    if self.arena_loadout is not None:
                        self.send_practice_report()
                    bio = self.map_mode == BIOCHEMICAL_ENTRY
                    countdown = PRACTICE_COUNTDOWN
                    self.send(pkt_common_countdown(4, "(TIME)", countdown, countdown),
                              note="Practice pre-battle countdown")
                    time.sleep(countdown)
                    self.send(pkt_common_cancel(4), note="Practice pre-battle countdown finished")
                    for bot in self.practice_bots.values():
                        if bot.camp != 1:
                            self.send_bot_appear(bot)
                    self.update_practice_visibility()
                    self.send(frame(52, 102), note="START_BATTLE after APPEAR and client-ready")
                    if bio:
                        if not self.run_biochemical_preparation():
                            return
                        with self.practice_hit_lock:
                            self.transform_biochemical(random.choice([0, *self.practice_bots]), 0, time.monotonic())
                            self.send_practice_player_damage()
                            self.update_practice_visibility()
                    self.send(pkt_common_message(5, "战斗开始"), note="Practice battle start announcement")
                    practice_started = True
                    duration = (self.bio_duration if bio else ENCOUNTER_BATTLE_SECONDS
                                if self.map_rule == "encounter" else
                                max(PRACTICE_CAPTURE_MIN_BATTLE_SECONDS, int(t_end - t_start)))
                    self.practice_duration = duration
                    self.practice_battle_deadline = time.monotonic() + duration
                    self.practice_flag_threshold = random.randint(4, 7) if self.flag_center else None
                    self.arena_active.set()
                    self.send_practice_commander_skill()
                    # Message 11 switches the battle HUD from its default wait label to a timer.
                    self.send(pkt_common_countdown(11, "", duration, duration), note="Practice battle timer")
                    if self.arena_loadout is not None:
                        threading.Thread(target=self.update_practice_target, daemon=True).start()
            if duration is not None:
                self.practice_finished.wait(duration)
            else:
                wait = self.camp_t0 + t_end - time.time()
                if wait > 0:
                    time.sleep(wait)
            if self.connection_closed.is_set():
                return
            since = time.time() - self.camp_t0
            with self.practice_hit_lock:
                self.arena_active.clear()
                if self.practice_spawn and self.arena_loadout is not None:
                    self.expire_practice_hero_buffs(math.inf)
                    self.practice_capture.close(self.send)
                    if practice_started:
                        self.settle_practice_tasks()
                        if self.practice_room is not None:
                            report = self.practice_settlement_frame()
                            with self.parts_state.lock:
                                self.practice_room.pending_battle_report = report
                self.send(frame(52, 101, b""),
                          note="ARENAGOROOM since_loadbegin=%.2fs" % since)
            self.rec.write(event="note", port=self.port,
                           message=("arena_end 发完 52/100 + 52/101" if t_start is not None
                                    else "arena_end 发完 52/101（单段）"))
        except Exception as ex:
            self.rec.write(event="note", port=self.port,
                           message="arena_end aborted: %s: %s" % (type(ex).__name__, ex))

    def pump(self):
        acc = b""
        try:
            while True:
                try:
                    chunk = self.sock.recv(65536)
                except OSError as e:
                    self.rec.write(event="error", port=self.port, message="recv failed: %s" % e)
                    return
                if not chunk:
                    return
                self.nbytes += len(chunk)
                acc += chunk
                while len(acc) >= 4:
                    ln = acc[0] | (acc[1] << 8)
                    if ln < MIN_LEN or ln > MAX_LEN:
                        self.rec.write(event="error", port=self.port,
                                       message="badlen %d, buffer dropped" % ln)
                        acc = b""
                        break
                    if len(acc) < ln:
                        break
                    whole, acc = acc[:ln], acc[ln:]
                    self.on_packet(whole)
        finally:
            self.connection_closed.set()
            self.arena_active.clear()
            self.practice_finished.set()
            self.rec.write(event="close", port=self.port, peer=self.peer,
                           bytes=self.nbytes, packets=self.npackets)

    def on_packet(self, whole):
        ptype, cmd = whole[2], whole[3]
        self.npackets += 1
        self.rec.packets += 1
        after_n = None
        if self.handshake_done:
            self.post_handshake += 1
            after_n = self.post_handshake
        self.rec.write(
            event="recv",
            port=self.port,
            type=ptype,
            cmd=cmd,
            len=len(whole),
            hex=whole.hex(),
            after=self.last_sent,          # 我们最后发出的一条（可能被心跳回显覆盖）
            post_handshake=after_n,        # 握手完成后的第几包，None = 握手前就来的
        )
        if ptype == 0 and cmd == 2:                      # 心跳必须回，否则客户端会断
            self.send(frame(0, 2, whole[4:]), note="KEEPALIVE echo")
            if self.port == self.base + 1 and self.depot_ready and self.parts_state is not None:
                with self.parts_state.lock:
                    previous = self.parts_state.fuel
                    fuel = self.parts_state.fuel_now()
                    if fuel != previous:
                        try:
                            self.parts_state.save_fuel(fuel, self.parts_state.balances)
                        except OSError as exc:
                            self.rec.write(event="fuel_error", port=self.port, message=str(exc))
                        else:
                            self.parts_state.fuel_status(fuel, self.send)
                            if fuel["amount"] != previous["amount"]:
                                self.send(frame(21, 106, pb_uint(1, fuel["amount"])), "fuel recovered")
        elif self.port == self.base and ptype == 2 and cmd == 4:
            # 客户端登录包。照探针 OnLoginVersion 的时序补登录成功应答：
            # 2/104 → 50ms → 2/103 → 200ms → 2/101，客户端才会往下走
            adv = self.advertise or ("127.0.0.1", self.base + 1)
            self.send(pkt_version(VERSION), note="VERSION after 2/4")
            time.sleep(0.05)
            self.send(pkt_svrlist(adv[0], adv[1], "第一战列", "单机测试版"),
                      note="SVRLIST advertise=%s:%d" % adv)
            time.sleep(0.2)
            self.send(pkt_login_ok(), note="LOGINOK")
        elif self.port == self.base + 1 and ptype == 20 and cmd == 2:
            self.send(pkt_room_ready(VERSION), note="ROOMREADY")
            time.sleep(0.06)
            self.send(pkt_room_login2_ok("1001", "local_session"), note="ROOMLOGIN2OK")
        elif self.port == self.base + 1 and ptype == 20 and cmd == 1:
            # 客户端把 2/101 的账号密钥原样回填（探针把这条叫 repeat login，同样不回包）。
            # 它是地毯的起点：之后不推 depot，客户端就只剩 68/18 与心跳。
            if self.depot and not self.depot_done:
                self.depot_done = True
                threading.Thread(target=self.push_depot, daemon=True).start()
            elif self.parts_state is not None:
                with self.parts_state.lock:
                    if self.parts_state.carried_slots or self.parts_state.carried_spent:
                        self.send(self.parts_state.carried_pack_frame(), "Carried ammo after battle")
                    if self.match_return_pending:
                        self.roulette_tier = None
                        self.roulette_prizes = None
                        self.parts_state.open_roulette_module(lambda packet: self.send(packet, "roulette return"))
                        self.send(self.parts_state.task_list_frame(), "Tasks after battle")
                        # The client clears its matching flag when it handles the room's match-leave message.
                        self.send(pkt_match_cancel_ok(), "Clear garage matching state after battle")
                        self.match_return_pending = False
                    if self.pending_durability is not None:
                        tank = self.pending_durability
                        self.send(self.parts_state.durability_frame(tank), "Durability after battle")
                        if self.parts_state.settings[0] and self.parts_state.repair_quote(tank)[1]:
                            self.send(pkt_common_message(msg="金币不足，未自动修复"))
                        self.pending_durability = None
                    if self.parts_state.tasks.get("battle_extras"):
                        self.parts_state.send_battle_stats(self.send)
                        if "rank_xp" in self.parts_state.tasks:
                            self.parts_state.send_military_profile(self.send)
                    if self.pending_battle_report is not None:
                        self.send(self.pending_battle_report, "Practice garage battle report")
                        self.pending_battle_report = None
            else:
                self.rec.write(event="note", port=self.port,
                               message="20/1 到达，depot=%s，不推送" % (len(self.depot),))
        elif (self.port == self.base + 1 and (ptype, cmd) in ((41, 0), (35, 4))
              and self.parts_state is not None and self.depot_ready):
            try:
                self.parts_state.maintenance_request(ptype, whole[4:], self.send)
            except (ValueError, OSError) as exc:
                if ptype == 41:
                    self.send(self.parts_state.settings_frame(), "restore settings")
                self.send(pkt_common_message(msg=str(exc) if isinstance(exc, ValueError) else "保存失败，请重试"))
        elif (self.port == self.base + 1 and (ptype, cmd) == (39, 0)
              and self.parts_state is not None and self.depot_ready):
            try:
                moved = self.parts_state.move_carried_item(
                    whole[4:], lambda packet: self.send(packet, "Move carried item"))
                if moved:
                    self.rec.write(event="carried_move", **moved)
            except (OSError, ValueError) as exc:
                self.rec.write(event="carried_move_error", port=self.port, message=str(exc))
                self.send(pkt_common_message(msg=str(exc) if isinstance(exc, ValueError)
                                             else "道具存档失败，请重试"), "Move carried item rejected")
        elif (self.port == self.base + 1 and ptype == 21 and cmd in (3, 4)
              and self.parts_state is not None and self.depot_done):
            try:
                self.parts_state.rename_request(cmd, whole[4:], lambda packet: self.send(packet, "profile"))
            except (OSError, ValueError) as exc:
                self.send(frame(21, 116, pb_bytes(1, str(exc))), "profile rejected")
        elif (self.port == self.base + 1 and ptype == 49 and cmd == 0
              and self.parts_state is not None and self.depot_done):
            try:
                self.parts_state.purchase_fuel(lambda packet: self.send(packet, "fuel purchase"))
            except (OSError, ValueError) as exc:
                self.send(pkt_common_message(msg=str(exc)), "fuel purchase rejected")
        elif (self.port == self.base + 1 and ptype == 60 and cmd in (1, 3)
              and self.parts_state is not None and (self.depot_ready or (cmd == 1 and self.depot_done))):
            if cmd == 1:
                self.send(self.parts_state.task_list_frame(), "Task list initialized")
            else:
                try:
                    self.parts_state.claim_task(whole[4:], lambda packet: self.send(packet, "Task claim"))
                except (OSError, ValueError) as exc:
                    self.rec.write(event="task_claim_error", message=str(exc))
                    self.send(pkt_common_message(msg="任务奖励领取失败，请重新打开任务面板"), "Task claim rejected")
        elif (self.port == self.base + 1 and ptype == 60 and cmd in (2, 4)
              and self.parts_state is not None and self.depot_ready):
            if cmd == 2:
                with self.parts_state.lock:
                    self.send(self.parts_state.free_fuel_activity_frame(), "Free fuel activity")
            else:
                try:
                    activity = required_field(whole[4:], 1, 0)
                    offer_id = required_field(whole[4:], 2, 0)
                    if activity != FREE_FUEL_ACTIVITY:
                        return
                    reply = pb_uint(1, activity) + pb_uint(2, offer_id)
                    amount = self.parts_state.claim_free_fuel(
                        offer_id, lambda packet: self.send(packet, "Free fuel granted"))
                except ValueError as exc:
                    self.send(pkt_common_message(msg=str(exc)), "Free fuel rejected")
                except OSError as exc:
                    self.rec.write(event="free_fuel_error", message=str(exc))
                    self.send(pkt_common_message(msg="燃油存档失败，请重试"), "Free fuel save error")
                else:
                    self.send(frame(60, 4, reply + pb_uint(3, 5)), "Free fuel claimed")
                    self.rec.write(event="free_fuel_claim", offer=offer_id, amount=amount)
        elif (self.port == self.base + 1 and ptype == 66 and cmd in (1, 2, 3, 4, 5)
              and self.parts_state is not None and self.depot_done):
            try:
                if cmd == 1:
                    tier = required_field(whole[4:], 1, 0) - 1
                    if not 0 <= tier < len(ROULETTE_POOLS):
                        raise ValueError("打靶场无效")
                    self.roulette_tier = tier
                if self.roulette_tier is not None:
                    prizes = self.parts_state.roulette_request(
                        self.roulette_tier, cmd, lambda packet: self.send(packet, "roulette"))
                    # Only single shots send a completion message. Never grant twice.
                    if cmd == 3 and self.roulette_prizes:
                        self.send(gift_reward_frame(self.roulette_prizes), "roulette single result")
                    self.roulette_prizes = prizes if cmd == 2 else None
                    if cmd == 4:
                        self.send(gift_reward_frame(prizes), "roulette ten results")
            except (OSError, ValueError) as exc:
                self.send(pkt_common_message(msg=str(exc)), "roulette rejected")
        elif (self.port == self.base + 1 and ptype == 45 and cmd in (1, 2, 3, 4, 5)
              and self.parts_state is not None and self.depot_done):
            try:
                self.parts_state.mailbox_request(cmd, whole[4:], lambda packet: self.send(packet, "mailbox"))
            except (OSError, ValueError) as exc:
                self.send(pkt_common_message(msg=str(exc)), "mailbox rejected")
        elif (self.port == self.base + 1 and ptype == 40 and cmd in (0, 1, 2, 3, 4, 8, 9, 10)
              and self.parts_state is not None and self.depot_done):
            try:
                self.parts_state.crew_request(cmd, whole[4:], lambda packet: self.send(packet, "crew"))
                self.rec.write(event="crew_request", cmd=cmd)
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), "crew rejected")
            except (KeyError, OSError) as exc:
                self.rec.write(event="crew_error", cmd=cmd, message=str(exc))
                self.send(pkt_common_message(msg="成员操作失败，请重试"), "crew error")
        elif (self.port == self.base + 1 and (ptype, cmd) == (36, 1)
              and self.parts_state is not None and self.depot_ready):
            try:
                purchase = self.parts_state.purchase_ammo(
                    whole[4:], lambda packet: self.send(packet, "Garage ammo purchase"))
                self.rec.write(event="carried_purchase", **purchase)
            except (OSError, ValueError) as exc:
                self.rec.write(event="carried_purchase_error", port=self.port, message=str(exc))
                self.send(pkt_common_message(msg=str(exc) if isinstance(exc, ValueError)
                                             else "道具存档失败，请重试"), "Garage ammo purchase rejected")
        elif (self.port == self.base + 1 and (ptype, cmd) in ((39, 1), (36, 2))
              and self.parts_state is not None and self.depot_done):
            try:
                pack = required_field(whole[4:], 1, 0)
                item_id = required_field(whole[4:], 2, 2)
                count = required_field(whole[4:], 3, 0)
                sell = ptype == 36
                item = self.parts_state.warehouse_transaction(
                    sell, pack, item_id, count, lambda packet: self.send(packet, "warehouse"))
                self.rec.write(event="warehouse_sale" if sell else "warehouse_use", item=item, count=count)
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), "warehouse rejected")
            except OSError as exc:
                self.rec.write(event="warehouse_error", message=str(exc))
                self.send(pkt_common_message(msg="仓库存档失败，请重试"), "warehouse error")
        elif (self.port == self.base + 1 and (ptype, cmd) == (69, 1)
              and self.parts_state is not None and self.depot_done):
            try:
                sku = required_field(whole[4:], 1, 0)
                self.parts_state.buy_gift(sku, lambda packet: self.send(packet, "gift shop"))
                self.rec.write(event="gift_shop_purchase", sku=sku)
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), "gift shop rejected")
            except OSError as exc:
                self.rec.write(event="gift_shop_error", message=str(exc))
                self.send(pkt_common_message(msg="商城存档失败，请重试"), "gift shop error")
        elif (self.port == self.base + 1 and ptype == 36 and cmd == 3
              and self.parts_state is not None and self.parts_state.supply_enabled
              and self.depot_done):
            exchange = False
            try:
                pack_id = required_field(whole[4:], 1, 0)
                exchange = COIN_EXCHANGE_ID_BASE < pack_id <= COIN_EXCHANGE_ID_BASE + len(COIN_EXCHANGES)
                if exchange:
                    balances = self.parts_state.exchange_coins(
                        pack_id, lambda packet: self.send(packet, "coin exchange"))
                    self.rec.write(event="coin_exchange", port=self.port,
                                   pack_id=pack_id, balances=balances)
                    return
                tier = str(pack_id - SUPPLY_PACK_ID_BASE)
                result = self.parts_state.supply_request(tier)
            except ValueError as exc:
                notice = str(exc) if exchange else "此补给档位不可领取"
                self.send(pkt_common_message(msg=notice), note="currency pack rejected")
            except OSError as exc:
                self.rec.write(event="currency_pack_error", port=self.port, message=str(exc))
                self.send(pkt_common_message(msg="存档失败，请重试"), note="currency pack error")
            else:
                self.rec.write(event="offline_supply", port=self.port, outcome=result["outcome"],
                               tier=tier, balances=result["balances"])
                notice = "免费补给已到账" if result["outcome"] == "claimed" else "该档补给已领取"
                self.send(pkt_common_message(msg=notice), note="offline supply receipt")
        elif (self.port == self.base + 1 and ptype == 35 and cmd == 1
              and self.parts_state is not None and self.depot_done):
            try:
                self.parts_state.buy_special_tank(whole[4:], lambda pkt: self.send(pkt, note="Tank purchase"))
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), note="Tank purchase rejected")
            except OSError:
                self.send(pkt_common_message(msg="购买保存失败，请重试"))
        elif (self.port == self.base + 1 and ptype == 35 and cmd in (2, 6)
              and self.parts_state is not None and self.depot_done):
            try:
                change = self.parts_state.update_carport(
                    whole, lambda update: self.send(update, note="garage position"))
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), note="garage request rejected")
                self.rec.write(event="garage_rejected", port=self.port, cmd=cmd, message=str(exc))
            except OSError as exc:
                self.rec.write(event="garage_error", port=self.port, cmd=cmd, message=str(exc))
            else:
                self.rec.write(event="garage_change", port=self.port, cmd=cmd, **change)
        elif (self.port == self.base + 1 and ptype == 35 and cmd in (5, 7)
              and self.parts_state is not None and self.depot_done):
            try:
                change = self.parts_state.paint_request(
                    cmd, whole[4:], lambda update: self.send(update, "paint"))
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), "paint request rejected")
                self.rec.write(event="paint_rejected", port=self.port, cmd=cmd, message=str(exc))
            except OSError as exc:
                self.rec.write(event="paint_error", port=self.port, cmd=cmd, message=str(exc))
            else:
                self.rec.write(event="paint_request", port=self.port, cmd=cmd, **change)
        elif (self.port == self.base + 1 and ptype == 35 and cmd in (3, 9, 10, 11)
              and self.parts_state is not None and self.depot_done):
            try:
                change = self.parts_state.technology_request(
                    cmd, whole[4:], lambda update: self.send(update, note="technology"))
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), note="technology request rejected")
                self.rec.write(event="technology_rejected", port=self.port, cmd=cmd, message=str(exc))
            except OSError as exc:
                self.rec.write(event="technology_error", port=self.port, cmd=cmd, message=str(exc))
            else:
                self.rec.write(event="technology_request", port=self.port, cmd=cmd, **change)
        elif (self.port == self.base + 1 and ptype == 35 and cmd in (12, 15)
              and self.parts_state is not None and self.depot_done):
            try:
                tank, part_id, level, success = self.parts_state.buy_or_upgrade_part(
                    whole, lambda update: self.send(update, note="part purchase or upgrade"))
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), note="part transaction rejected")
                self.rec.write(event="part_rejected", port=self.port, cmd=cmd, message=str(exc))
            except OSError as exc:
                self.rec.write(event="part_error", port=self.port, cmd=cmd, message=str(exc))
            else:
                self.rec.write(event="part_transaction", port=self.port, cmd=cmd, tank=tank,
                               part_id=part_id, level=level, success=success)
        elif (self.port == self.base + 1 and ptype == 35 and cmd in (13, 14)
              and self.parts_state is not None and self.depot_done):
            try:
                tank, part_id, previous, equipped = self.parts_state.apply_request(
                    whole, lambda update: self.send(update, note="parts state"))
            except ValueError as exc:
                self.rec.write(event="part_rejected", port=self.port, cmd=cmd, message=str(exc))
            except OSError as exc:
                self.rec.write(event="part_error", port=self.port, cmd=cmd, message=str(exc))
            else:
                self.rec.write(event="part_state", port=self.port, cmd=cmd, tank=tank,
                               part_id=part_id, previous=previous, equipped=equipped)
        elif (self.port == self.base + 1 and ptype == 35 and cmd == 18
              and self.parts_state is not None and self.depot_done):
            try:
                result = self.parts_state.evolve_tank(whole[4:], lambda packet: self.send(packet, "tank evolution"))
            except (OSError, ValueError) as exc:
                self.send(pkt_common_message(msg=str(exc)), "tank evolution rejected")
                self.rec.write(event="tank_evolution_rejected", message=str(exc))
            else:
                self.rec.write(event="tank_evolution", **result)
        elif (self.port == self.base + 1 and ptype == 35 and cmd == 16
              and self.parts_state is not None and self.depot_done):
            try:
                tank, slots, balances = self.parts_state.buy_slot(
                    whole, lambda update: self.send(update, note="slot purchase"))
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), note="slot purchase rejected")
                self.rec.write(event="slot_rejected", port=self.port, message=str(exc))
            except OSError as exc:
                self.rec.write(event="slot_error", port=self.port, message=str(exc))
            else:
                self.rec.write(event="slot_purchase", port=self.port, tank=tank,
                               slots=slots, balances=balances)
        elif (self.port == self.base + 1 and ptype == 75 and cmd in (1, 2)
              and self.parts_state is not None and self.depot_done):
            self.request_encounter(cmd, whole[4:])
        elif self.port == self.base + 1 and ptype == 25 and cmd == 1:
            # 25/1 TCM_ROOM_MATCH_ENTER：客户端进了匹配队列，先回 25/100
            # field3 是 TankID（TCM_ROOM_MATCH_ENTER.cs 的 IsRequired 字段），
            # 车库选中哪台车就报哪台的 ID：T2 → "3"，KV1 → "96"。
            tid = parse_match_tank(whole)
            requested_mode = next((value for key, wire, value, _ in protobuf_fields(whole[4:])
                                   if (key, wire) == (2, 0)), 0)
            loadout = None
            with self.match_lock:
                if self.match_token is not None:
                    return
                if self.parts_state is not None:
                    with self.parts_state.lock:
                        if self.parts_state.fuel_now()["amount"] == 0:
                            self.send(pkt_match_cancel_ok(), "fuel insufficient")
                            self.send(pkt_common_message(msg="燃油不足，请先补充燃油"))
                            return
                        admission = self.parts_state.fuel_admission
                        if admission is not None and admission[0] is self and admission[1] > time.monotonic():
                            return
                        if self.match_start and self.parts_state.battle_catalog:
                            try:
                                loadout = self.parts_state.battle_loadout(tid)
                                loadout["requested_mode"] = requested_mode
                            except ValueError as exc:
                                self.send(pkt_match_cancel_ok(), "invalid loadout")
                                self.send(pkt_common_message(msg=str(exc)))
                                return
                self.send(pkt_match_wait(0), note="MATCHWAIT after 25/1")
                if self.match_start and (self.match_start_repeat or not self.match_start_done):
                    self.match_token = object()
                    threading.Thread(target=self.push_match_start, args=(self.match_token, loadout),
                                     daemon=True).start()
        elif self.port == self.base + 1 and ptype == 25 and cmd == 3:
            # 25/3 TCM_ROOM_MATCH_CANCEL：客户端点了取消，回 25/101
            with self.match_lock:
                self.match_token = None
                if self.parts_state is not None:
                    with self.parts_state.lock:
                        admission = self.parts_state.fuel_admission
                        if admission is not None and admission[0] is self:
                            self.parts_state.fuel_admission = None
                self.send(pkt_match_cancel_ok(), note="MATCHCANCELOK after 25/3")
        elif self.port == self.base + 2 and ptype == 50 and cmd == 1:
            # 50/1 TCM_ARENA_LOGIN：field1 loginuserid + field2 loginuserkey。
            # 这是客户端收到 50/100 之后的第一条上行，收到就说明战场登录这一跳通了。
            self.rec.write(event="note", port=self.port,
                           message="收到 50/1 ARENALOGIN len=%d，战场登录已建立" % len(whole))
            if self.arena_login_fail and not self.arena_done:
                # C02-03 第三组：50/101 TSM_ARENA_LOGINFAIL，替掉 51/101。
                self.arena_done = True
                self.send(pkt_arena_loginfail(self.arena_login_fail),
                          note="LOGINFAIL after 50/1 errmsg=%s" % self.arena_login_fail)
                self.rec.write(event="note", port=self.port,
                               message="50/1 到达，改发 50/101，不推 51/101")
                return
            mode = self.arena[0] if self.arena else "none"
            mapid = self.arena[1] if self.arena else 52
            hero_ready = self.arena[3] if self.arena and len(self.arena) > 3 else True
            hero_progress = self.arena[4] if self.arena and len(self.arena) > 4 else 100
            if mode in ("begin", "full") and not self.arena_done:
                if self.parts_state is not None:
                    with self.parts_state.lock:
                        admission = self.parts_state.fuel_admission
                        self.parts_state.fuel_admission = None
                        if self.match_start and (admission is None or admission[1] <= time.monotonic()):
                            self.send(pkt_arena_loginfail("出战请求已失效，请返回车库重新匹配"), "no admission")
                            return
                        if admission is not None and admission[1] > time.monotonic():
                            self.arena_loadout = admission[2]
                            if self.practice_spawn:
                                try:
                                    seq, rotation = next_match(self.parts_state.map_rotation,
                                                               self.arena_loadout.get("requested_mode"), mapid)
                                    self.configure_map(seq)
                                    mapid = self.arena[1]
                                    self.setup_practice_bots()
                                except (OSError, ValueError, KeyError, TypeError, IndexError, struct.error) as exc:
                                    self.rec.write(event="practice_setup_error", message=str(exc))
                                    self.send(pkt_arena_loginfail("本地战斗配置未就绪"), "practice setup rejected")
                                    return
                            encounter_entry = "encounter_price" in self.arena_loadout
                            balances = self.parts_state.balances
                            try:
                                if encounter_entry:
                                    self.parts_state.use_encounter_attempt(
                                        self.arena_loadout["encounter_price"],
                                        rotation=rotation if self.practice_spawn else None)
                                else:
                                    fuel = self.parts_state.use_battle_fuel(rotation if self.practice_spawn else None)
                            except (OSError, ValueError) as exc:
                                self.send(pkt_arena_loginfail(str(exc)), "battle admission rejected")
                                return
                            room = admission[0]
                            self.practice_room = room
                            room.match_start_done = True
                            room.match_return_pending = True
                            try:
                                if encounter_entry:
                                    self.parts_state.send_balance_changes(balances, room.send)
                                    room.send_encounter_status()
                                else:
                                    self.parts_state.fuel_status(fuel, room.send)
                                    room.send(frame(21, 106, pb_uint(1, fuel["amount"])), "battle fuel")
                            except OSError:
                                pass
                loadout = self.arena_loadout
                self.arena_done = True
                hero = None if loadout is None else arena_load_hero(
                    name=loadout["name"], load_ready=hero_ready, progress=hero_progress,
                    tank_shape_id=loadout["shape"], std_tank_id=loadout["standard"],
                    level=loadout["rank_level"], evolution_level=loadout["evolution"],
                )
                heroes = [hero] if hero else None
                if heroes:
                    for bot in self.practice_bots.values():
                        data = bot.loadout
                        heroes.append(arena_load_hero(index=bot.index, hid=bot.player_id, name=data["name"],
                                                      camp=bot.camp, tank_shape_id=data["shape"],
                                                      std_tank_id=data["standard"], level=data["rank_level"],
                                                      evolution_level=data["evolution"]))
                skies = PRACTICE_SKIES_BY_MAP.get(mapid) if loadout else None
                sky = random.choice(skies) if skies else 0
                self.rec.write(event="practice_weather", mapid=mapid, sky=sky)
                self.send(pkt_arena_load_begin(mapid, sky=sky, map_name=self.map_name, map_mode=self.map_mode,
                                               battle_type=int(not (loadout and self.practice_capture) or self.map_rule == "encounter"),
                                               hero_ready=hero_ready,
                                               hero_progress=hero_progress, heros=heroes),
                          note="LOADBEGIN mapid=%d hero_ready=%s hero_progress=%d"
                               % (mapid, hero_ready, hero_progress))
                self.camp_t0 = time.time()
                if mode == "full":
                    threading.Thread(target=self.push_self_hero, daemon=True).start()
                if mode == "full" and self.arena_appear and not self.arena_appear_done:
                    threading.Thread(target=self.push_arena_appear, daemon=True).start()
                if self.camp_seq and not self.camp_seq_done:
                    self.camp_seq_done = True
                    threading.Thread(target=self.push_camp_seq, daemon=True).start()
                if self.arena_end and not self.arena_end_done:
                    self.arena_end_done = True
                    threading.Thread(target=self.push_arena_end, daemon=True).start()
            elif mode == "none":
                self.rec.write(event="note", port=self.port,
                               message="50/1 到达，不推 51/101")
        elif self.port == self.base + 2 and ptype == 51 and cmd == 1:
            # 51/1 TCM_ARENA_CLIENT_READY：客户端加载完成上行，空体（注册 63）。
            self.arena_client_ready.set()
            self.rec.write(event="note", port=self.port,
                           message="收到 51/1 ARENACLIENTREADY len=%d" % len(whole))
            if self.ready_probe and not self.ready_probe_done:
                self.ready_probe_done = True
                threading.Thread(target=self.push_ready_probe, daemon=True).start()
            elif not self.ready_probe:
                self.rec.write(event="note", port=self.port,
                               message="51/1 到达，不推 51/105")
        elif (self.port == self.base + 2 and ptype == 52 and cmd in (0, 1, 2)
              and self.practice_spawn):
            self.update_practice_player_position(cmd, whole[4:])
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 10) and self.arena_active.is_set():
            self.handle_arena_shot(whole[4:])
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 11) and self.practice_spawn:
            self.handle_practice_hit(whole[4:])
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 12) and self.practice_spawn:
            self.request_practice_revive()
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 30) and self.practice_spawn:
            self.use_practice_tool(whole[4:])
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 40) and self.practice_spawn:
            self.claim_practice_drop(whole[4:])
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 70) and self.map_mode == BIOCHEMICAL_ENTRY:
            self.purchase_biochemical_upgrade(whole[4:])
        elif self.port == self.base + 2 and (ptype, cmd) == (52, 71) and self.practice_spawn:
            self.request_practice_commander_skill(whole[4:])

    def practice_player_can_fire(self, now):
        return bool(self.practice_player_hp
                    and (self.map_mode != BIOCHEMICAL_ENTRY or self.bio_forms)
                    and self.practice_player_effects.get(SILENCE_SHELL_ITEM, 0) <= now)

    def practice_gunner_injured(self, index, now):
        injuries = self.practice_effects(index) if index else self.practice_player_damage
        return injuries.get(8, 0) > now

    def practice_barrel_damaged(self, index, now):
        injuries = self.practice_effects(index) if index else self.practice_player_damage
        return injuries.get(2, 0) > now

    def handle_arena_shot(self, body):
        if self.arena_loadout is None:
            return
        try:
            standard = required_field(body, 5, 0)
            tick = required_field(body, 1, 0)
            fire_type = required_field(body, 6, 0)
            target = required_field(body, 2, 0)
            position = required_field(body, 3, 2)
            if self.player_camp == 2:
                with self.practice_hit_lock:
                    now = time.monotonic()
                    if (not self.arena_active.is_set() or standard not in (0, BIO_AMMO)
                            or not self.practice_player_can_fire(now) or not self.reserve_biochemical_shot(0, now)):
                        return
                    self.practice_shots += 1
                    self.practice_pending_hit = None
                    if target in self.practice_bots and self.practice_camp(target) == 1:
                        self.practice_pending_hit = (standard, position, target)
                return
            if self.arena_loadout["artillery"] and fire_type == 3:
                bot = self.practice_bots.get(target)
                if bot and bot.camp != self.player_camp:
                    # Tank impacts arrive as 52/10 + 52/11, with no separate launch packet.
                    self.practice_pending_artillery_hit = ((target, tick, standard, position)
                        if self.practice_player_can_fire(time.monotonic()) else None)
                else:
                    self.practice_pending_artillery_hit = None
                    self.handle_player_artillery_impact(target, tick, standard, position)
                return
            self.practice_pending_hit = None
            self.practice_pending_flame_hit = None
            magazine_shot = not standard and self.arena_loadout["magazine"]
            if not magazine_shot and not self.practice_player_can_fire(time.monotonic()):
                return
            is_flame = not standard and self.arena_loadout["flame"] is not None
            if not standard and (is_flame or fire_type == FLAMETHROWER_FIRE_TYPE):
                with self.practice_hit_lock:
                    if not self.arena_active.is_set() or not self.spend_flame_energy(tick, time.monotonic()):
                        return
                    targets = tuple(required_field(row, 1, 0) for field, wire, row, _ in protobuf_fields(body)
                                    if (field, wire) == (7, 2))
                    self.practice_shots += 1
                    if targets:
                        self.practice_pending_flame_hit = (position, targets)
                self.break_practice_player_stealth()
                return
            elif magazine_shot:
                with self.practice_hit_lock:
                    if not self.arena_active.is_set():
                        return
                    if not self.spend_magazine_round(tick, time.monotonic()):
                        self.send_magazine_count("resync")
                        return
            hit = None
            bot = self.practice_bots.get(target)
            # Spotting distance is not a projectile range. Unity already raycast the shot.
            if bot and bot.camp != self.player_camp and bot.hp:
                yaw = struct.unpack("<f", required_field(body, 4, 5))[0]
                if math.isfinite(yaw):
                    hit = standard, position, target
            if not standard:
                self.break_practice_player_stealth()
                self.practice_pending_hit = hit
                self.practice_shots += 1
                return
            now = time.monotonic()
            if tick in self.arena_special_shots or now - self.last_special_shot < 2.0:
                return
            spent = self.spend_arena_carried_item(standard)
        except (OSError, ValueError) as exc:
            self.rec.write(event="arena_shot_error", port=self.port, message=str(exc))
            return
        if spent is not None:
            self.break_practice_player_stealth()
            self.practice_shots += 1
            self.arena_special_shots.add(tick)
            self.last_special_shot = now
            self.practice_pending_hit = hit
            self.send_arena_carried_count(*spent, note="Special round consumed")

    def break_practice_player_stealth(self):
        with self.practice_hit_lock:
            self.break_practice_stealth_locked(0, time.monotonic())

    def break_practice_stealth_locked(self, index, now, *, destroyed=False):
        net = self.practice_effects(index).pop(CAMO_NET_ITEM, None)
        if net is not None:
            if index:
                self.clear_bot_visual(self.practice_bots[index], CAMO_NET_BUFF)
            else:
                self.clear_practice_hero_buff(CAMO_NET_BUFF)
        if destroyed or net is not None or "stealth" in self.practice_crew_effects.get(index, {}):
            self.remove_practice_crew_effect(index, "stealth", now, sync=False)
            self.send_practice_camouflage(index, False)

    def handle_player_artillery_impact(self, target, tick, ammo, position, *, confirmed=False):
        if ammo not in PRACTICE_AMMO_TYPES:
            return
        x, z, y = (struct.unpack("<f", required_field(position, field, 5))[0] for field in (1, 2, 3))
        impact = (x, y, z)
        if not all(math.isfinite(value) for value in impact):
            return
        launched = target == 0xffffffff
        event = (tick, ammo, launched, impact)
        with self.practice_hit_lock:
            if not self.arena_active.is_set() or event in self.practice_artillery_events:
                return
            self.practice_artillery_events.add(event)
            now = time.monotonic()
            key = (ammo, impact)
            pending = self.practice_artillery_pending.get(key, [])
            if not launched and pending:
                _, accepted = pending.pop(0)
                if not pending:
                    del self.practice_artillery_pending[key]
            else:
                # A confirmed tank impact belongs to a shell already in flight.
                accepted = confirmed or bool(launched and self.practice_player_can_fire(now))
                if accepted and ammo:
                    spent = self.spend_arena_carried_item(ammo) if now - self.last_special_shot >= 2 else None
                    accepted = spent is not None
                    if accepted:
                        self.last_special_shot = now
                        self.send_arena_carried_count(*spent, note="Artillery round consumed")
                if accepted:
                    self.break_practice_stealth_locked(0, now)
                    self.practice_shots += 1
                if launched:
                    self.practice_artillery_pending.setdefault(key, []).append((now + 12, accepted))
            if accepted and not launched and 0 <= x <= self.map_width and 0 <= z <= self.map_width and -3 <= y <= 30:
                self.resolve_practice_blast(0, impact, ammo, now)
            elif not accepted:
                self.rec.write(event="practice_artillery_rejected", target=target, ammo=ammo,
                               phase="launch" if launched else "impact", confirmed=confirmed)

    def spend_arena_carried_item(self, standard):
        instances = {required_field(item, 1, 2).decode("utf-8") for item in self.arena_loadout["items"]
                     if required_field(item, 3, 0) == standard}
        return self.parts_state.spend_carried_round(instances, standard)

    def send_arena_carried_count(self, item_id, count, note):
        update = frame(56, 2, pb_bytes(1, item_id) + pb_uint(2, count)) if count else frame(
            56, 3, pb_bytes(1, item_id))
        self.send(update, note=note)

    def use_practice_tool(self, body):
        try:
            standard = required_field(body, 1, 0)
        except ValueError:
            return
        cooldown = PRACTICE_TOOL_COOLDOWNS.get(standard)
        if cooldown is None:
            return
        with self.practice_hit_lock:
            now = time.monotonic()
            if (not self.arena_active.is_set() or not self.practice_player_hp or self.player_camp == 2
                    or now < self.practice_tool_ready_at.get(standard, 0)
                    or now - self.last_tool_use < 2
                    or (standard != REPAIR_KIT_ITEM and self.practice_player_can_fire(now)
                        and now - self.last_special_shot < 2)):
                return
            if standard == FIRE_EXTINGUISHER_ITEM and not any(
                    index == 0 for _, index, _, _ in self.practice_engine_fires):
                return
            try:
                spent = self.spend_arena_carried_item(standard)
            except OSError as exc:
                self.rec.write(event="practice_tool_error", item=standard, message=str(exc))
                self.send(pkt_common_message(msg="道具存档失败，请重试"), note="Practice tool rejected")
                return
            if spent is None:
                return
            self.practice_tool_ready_at[standard] = now + cooldown
            self.last_tool_use = now
            if standard != REPAIR_KIT_ITEM:
                self.last_special_shot = now
            if standard == 3000:
                self.send_arena_carried_count(*spent, note="Mine consumed")
                self.place_practice_mine(0, self.practice_player_position, now)
                return
            if standard == FIRE_EXTINGUISHER_ITEM:
                self.send_arena_carried_count(*spent, note="Fire extinguisher consumed")
                self.extinguish_practice_engine_fire(0)
                return
            if standard == 2090:
                self.send_arena_carried_count(*spent, note="Cleanse kit consumed")
                self.cleanse_practice_unit(0, now)
                return
            if standard == CAMO_NET_ITEM:
                self.practice_player_effects[standard] = now + CAMO_NET_SECONDS
                self.send_arena_carried_count(*spent, note="Camouflage net consumed")
                self.show_practice_hero_buff(CAMO_NET_BUFF, 0, CAMO_NET_SECONDS, now)
                self.send_practice_camouflage(0, True)
                self.rec.write(event="practice_camo_net_used", remaining=spent[1])
                return
            if standard == REFINED_FUEL_ITEM:
                self.practice_player_effects[standard] = now + REFINED_FUEL_SECONDS
                self.send_arena_carried_count(*spent, note="Refined fuel consumed")
                self.show_practice_hero_buff(REFINED_FUEL_BUFF, 0, REFINED_FUEL_SECONDS, now)
                self.send_practice_player_damage(now)
                self.rec.write(event="practice_refined_fuel_used", remaining=spent[1])
                return
            self.practice_repair_started = now
            self.practice_repair_ticks = 0
            self.send_arena_carried_count(*spent, note="Repair kit consumed")
            self.rec.write(event="practice_repair_kit_used", remaining=spent[1])
            self.heal_practice_player(self.arena_loadout["prop"][0] * 15 // 100)
            self.show_practice_hero_buff(REPAIR_KIT_BUFF, 0, REPAIR_KIT_SECONDS, now)

    def heal_practice_player(self, amount):
        maximum = self.practice_property(0, 0, time.monotonic())
        healed = min(maximum - self.practice_player_hp, amount)
        if healed > 0:
            self.practice_player_hp += healed
            self.send(frame(52, 140, pb_uint(1, self.practice_player_hp)), note="Repair kit HP")

    def tick_practice_repair(self, now):
        if self.practice_repair_started is None:
            return
        ticks = min(REPAIR_KIT_SECONDS, int(now - self.practice_repair_started))
        if ticks <= self.practice_repair_ticks:
            return
        total = self.arena_loadout["prop"][0] * 15 // 100
        amount = total * ticks // REPAIR_KIT_SECONDS - total * self.practice_repair_ticks // REPAIR_KIT_SECONDS
        self.heal_practice_player(amount)
        self.practice_repair_ticks = ticks
        if ticks == REPAIR_KIT_SECONDS:
            self.practice_repair_started = None

    def spend_flame_energy(self, tick, now):
        flame = self.arena_loadout["flame"]
        if not flame or not self.practice_player_can_fire(now):
            return False
        if self.flame_last_tick is not None:
            elapsed_ms = (tick - self.flame_last_tick) & 0xffffffff
            minimum_ms = max(1, self.practice_property(0, 2, now) - FIRE_TICK_TOLERANCE_MS)
            if not minimum_ms <= elapsed_ms < 0x80000000:
                return False
        self.restore_flame_energy(now)
        if self.flame_energy == 0:
            return False
        self.flame_last_tick = tick
        self.flame_energy -= 1
        self.flame_next_restore = now + flame[1] / 1000
        self.send_flame_energy("spent")
        return True

    def restore_flame_energy(self, now):
        if self.flame_next_restore is None or now < self.flame_next_restore:
            return
        capacity, recharge_ms = self.arena_loadout["flame"]
        interval = recharge_ms / 1000
        points = 1 + int((now - self.flame_next_restore) / interval)
        self.flame_energy = min(capacity, self.flame_energy + points)
        if self.flame_energy == capacity:
            self.flame_next_restore = None
        else:
            self.flame_next_restore += points * interval
        self.send_flame_energy("restored")

    def send_flame_energy(self, reason):
        self.send(frame(52, 133, pb_uint(1, self.flame_energy)), note=f"Flamethrower energy {reason}")
        self.rec.write(event="flame_energy", port=self.port, energy=self.flame_energy, reason=reason)

    def spend_magazine_round(self, tick, now):
        self.finish_magazine_reload(now)
        if not self.magazine_rounds or not self.practice_player_can_fire(now):
            return False
        if self.magazine_last_tick is not None:
            elapsed_ms = (tick - self.magazine_last_tick) & 0xffffffff
            # The client applies the short cooldown. Count each new launch once.
            if not 0 < elapsed_ms < 0x80000000:
                return False
        self.magazine_last_tick = tick
        self.magazine_rounds -= 1
        if self.magazine_rounds == 0:
            self.magazine_reload_started_at = now
            self.magazine_reload_at = now + self.practice_property(0, 38, now) / 1000
        self.send_magazine_count("spent")
        if self.magazine_rounds == 0:
            self.send_magazine_reload_timing(now)
        return True

    def sync_magazine_reload(self, now):
        if self.magazine_reload_at is None or now >= self.magazine_reload_at:
            return
        old_duration = self.magazine_reload_at - self.magazine_reload_started_at
        duration = self.practice_property(0, 38, now) / 1000
        if old_duration <= 0 or math.isclose(old_duration, duration, abs_tol=1e-6):
            return
        remaining = (self.magazine_reload_at - now) * duration / old_duration
        self.magazine_reload_at = now + remaining
        self.magazine_reload_started_at = self.magazine_reload_at - duration
        self.send_magazine_reload_timing(now)

    def finish_magazine_reload(self, now):
        self.sync_magazine_reload(now)
        if (self.magazine_reload_at is None or now < self.magazine_reload_at
                or not self.practice_player_hp):
            return
        self.magazine_rounds = self.arena_loadout["magazine"][0]
        self.magazine_reload_at = None
        self.magazine_reload_started_at = None
        self.send_magazine_count("reloaded")

    def send_magazine_count(self, reason):
        # A count of zero triggers the native whole-clip cooldown display.
        self.send(frame(52, 133, pb_uint(1, self.magazine_rounds)), note=f"Magazine {reason}")
        self.rec.write(event="magazine_count", port=self.port, rounds=self.magazine_rounds, reason=reason)

    def send_magazine_reload_timing(self, now):
        # Offline display properties. The next positive count still ends the reload.
        remaining = max(0, round((self.magazine_reload_at - now) * 1000))
        total = max(1, remaining, round((self.magazine_reload_at - self.magazine_reload_started_at) * 1000))
        self.send(frame(53, 2, encode_fight_properties({1000: remaining, 1001: total})),
                  note="Magazine reload timing")

    def handle_practice_hit(self, body):
        pending, self.practice_pending_hit = self.practice_pending_hit, None
        flame, self.practice_pending_flame_hit = self.practice_pending_flame_hit, None
        artillery, self.practice_pending_artillery_hit = self.practice_pending_artillery_hit, None
        if pending is None and artillery is None and flame is None:
            return
        try:
            target = required_field(body, 1, 0)
            ammo = required_field(body, 2, 0)
            plate = required_field(body, 3, 0)
            position = required_field(body, 5, 2)
            if flame is not None:
                targets = tuple(required_field(row, 1, 0) for field, wire, row, _ in protobuf_fields(body)
                                if (field, wire) == (4, 2))
        except ValueError:
            return
        if flame is not None:
            if not ammo and targets and target == targets[0] and flame == (position, targets):
                self.resolve_player_flame(targets)
            return
        if artillery is not None:
            expected_target, tick, expected_ammo, expected_position = artillery
            if (target, ammo, position) == (expected_target, expected_ammo, expected_position):
                self.handle_player_artillery_impact(target, tick, ammo, position, confirmed=True)
            return
        if pending != (ammo, position, target):
            return
        try:
            impact = tuple(struct.unpack("<f", required_field(position, field, 5))[0] for field in (1, 3, 2))
        except (ValueError, struct.error):
            return
        if not all(math.isfinite(value) for value in impact):
            return
        with self.practice_hit_lock:
            bot = self.practice_bots[target]
            if (not self.arena_active.is_set() or not bot.hp or not self.practice_player_hp
                    or bot.camp == self.player_camp):
                return
            if self.player_camp == 2:
                if self.apply_biochemical_contact(0, target, time.monotonic(), shot_reserved=True):
                    self.practice_hits += 1
                return
            if ammo not in PRACTICE_AMMO_TYPES:
                return
            # SimpleBullet.Fire sends hitInfo.point + direction, not the surface
            # itself. Trust the matched ATTACK/ATTACKOK pair and its HitTankPart.
            if plate > 2:
                approach = abs(angle_delta(bot.yaw, angle_to(bot.position, self.practice_player_position)))
                plate = 0 if approach <= 45 else 2 if approach >= 135 else 1
            self.practice_hits += 1
            self.resolve_practice_shell(0, target, plate, ammo, time.monotonic())

    @staticmethod
    def flame_attack_reach(loadout):
        if loadout["standard"] == 723:  # Steel Flamethrower Diaochan
            return math.inf
        return loadout["prop"][40] / 100

    def resolve_player_flame(self, targets):
        with self.practice_hit_lock:
            if not self.arena_active.is_set() or not self.practice_player_hp:
                return
            reach = self.flame_attack_reach(self.arena_loadout)
            now = time.monotonic()
            counted = False
            for target in dict.fromkeys(targets):
                bot = self.practice_bots.get(target)
                if not bot or bot.camp == self.player_camp or not bot.hp or planar_distance(self.practice_player_position, bot.position) > reach:
                    continue
                approach = abs(angle_delta(bot.yaw, angle_to(bot.position, self.practice_player_position)))
                plate = 0 if approach <= 45 else 2 if approach >= 135 else 1
                if not counted:
                    self.practice_hits += 1
                    counted = True
                self.resolve_practice_shell(0, target, plate, 0, now, flame=True)

    def configure_map(self, sequence):
        scene, rule, data = select_match(sequence, self.arena_loadout.get("requested_mode"), self.arena[1])
        self.arena = (self.arena[0], scene, *self.arena[2:])
        self.map_rule, self.map_name = rule, data["name"]
        self.capture_team_size = data.get("team_size", 2)
        self.map_mode = {"three": 5, "biochemical": BIOCHEMICAL_ENTRY}.get(rule, 1)
        if self.map_mode == BIOCHEMICAL_ENTRY:
            self.flag_center = None
            self.bio_duration = data["battle_seconds"]
        self.rec.write(event="practice_map", scene=scene, rule=rule, sequence=sequence,
                       team_size=self.capture_team_size if rule == "capture" else None)
        if scene == 52:
            return
        geo = self.practice_geometry = terrain(scene)
        self.map_width = geo.width
        if rule == "three":
            self.camps = (1, 2, 3)
        if rule == "capture":
            x, z, self.flag_radius = data["flag"]
            self.flag_center = (x, z)
        else:
            self.flag_center = None
        sites = data["three" if rule == "three" else "pairs"]
        if len(sites) != len(self.camps) or any(len(pair) != 2 for pair in sites):
            raise ValueError("invalid spawn pairs")
        self.map_sites = [[geo.point(*p) for p in pair] for pair in sites]
        points = sum(self.map_sites, [])
        if any(not geo.clear_path(p,p,2) or any(planar_distance(p,q)<6 for q in points[:i])
               for i,p in enumerate(points)):
            raise ValueError("blocked or overlapping spawn")
        random.shuffle(self.map_sites)
        self.practice_spawn = self.practice_player_position = self.map_sites[0][0]
        self.practice_target_position = self.map_sites[1][0]
        self.practice_spawn_yaw = self.practice_player_yaw = practice_spawn_yaw(self.practice_spawn, geo.width)
        self.map_patrol = tuple(geo.point(*p) for p in data["patrol"])
        if rule == "encounter":
            flag = data.get("flag")
            self.encounter_patrol_center = (tuple(flag[:2]) if flag else
                tuple(sum(point[axis] for point in self.map_patrol) / len(self.map_patrol)
                      for axis in (0, 2)))
        self.drop_pairs = data["drops"]

    def setup_practice_bots(self):
        if self.practice_geometry is None:
            self.practice_geometry = map052_geometry(biochemical=self.map_mode == BIOCHEMICAL_ENTRY)
        tier = self.parts_state.battle_catalog["tanks"][str(self.arena_loadout["standard"])][1]
        if tier != self.arena_loadout["tier"]:
            raise ValueError("Inconsistent garage tier")
        if self.map_rule == "encounter":
            self.setup_encounter_bots(tier)
            return
        if self.map_mode == BIOCHEMICAL_ENTRY:
            self.setup_biochemical_bots(tier)
            return
        first_enemy_lane = random.randrange(2)
        roster = [(1, 2, "敌方一号"), (2, 2, "敌方二号"), (3, 1, "友方一号")]
        if self.map_rule == "three":
            roster.extend([(4, 3, "第三方一号"), (5, 3, "第三方二号")])
        elif self.map_rule == "capture":
            numbers = "一二三四五六七"
            for number in range(3, self.capture_team_size + 1):
                roster.append((len(roster) + 1, 2, f"敌方{numbers[number - 1]}号"))
                roster.append((len(roster) + 1, 1, f"友方{numbers[number - 2]}号"))
        for index, camp, name in roster:
            loadout = self.parts_state.bot_battle_loadout(self.arena_loadout["tier"], name,
                                                          self.practice_geometry.hulls)
            if loadout["tier"] != tier:
                raise ValueError("Mixed-tier match")
            anchor = self.practice_spawn if camp == 1 else self.practice_target_position
            if self.map_rule == "capture" and index >= 4:
                spawn = self.capture_extra_spawn(anchor)
            else:
                spawn = (self.map_sites[camp-1][int(index in (2,3,5))] if self.map_sites else
                         self.bot_spawn_near(anchor, 0 if index == 1 else (-1 if index == 2 else 1)))
            opposing_type = self.arena_loadout["type"] if camp != 1 else self.practice_bots[1].loadout["type"]
            carried = [random.choice((1010, 1020, 1030)), random.choice((2050, 2090))]
            pool = [1010, 1020, 1030, 3000]
            if opposing_type == 2:
                carried.append(random.choice((1040, 1101)))
            if loadout["type"] == 0:
                pool += [2000, 2040]
            inventory = dict.fromkeys(carried + random.sample([item for item in pool if item not in carried],
                                                              4 - len(carried)), 2)
            if 1010 in inventory and random.randrange(2) == 0:
                del inventory[1010]
            yaw = practice_spawn_yaw(spawn, self.map_width)
            bot = self.practice_bots[index] = PracticeBot(index, camp, loadout, spawn, yaw, yaw, inventory)
            lane = (first_enemy_lane + index - 1) % 2 if camp != 1 else random.randrange(2)
            self.set_practice_bot_route(bot, lane)
            self.rec.write(event="practice_bot_loadout", index=index, camp=camp, tank=loadout["standard"],
                           rank=loadout["evolution"], hp=loadout["prop"][0], parts=loadout["parts"],
                           inventory=inventory, spawn=spawn)

    def setup_biochemical_bots(self, tier):
        anchor = self.practice_spawn
        occupied = [anchor]
        offsets = sorted(((dx, dz) for dx in range(-24, 25, 6) for dz in range(-24, 25, 6)),
                         key=lambda pair: pair[0] ** 2 + pair[1] ** 2)
        for dx, dz in offsets:
            spawn = (anchor[0] + dx, anchor[1], anchor[2] + dz)
            if (any(planar_distance(spawn, other) < 8 for other in occupied)
                    or not self.practice_geometry.clear_path(anchor, spawn, 2.5)):
                continue
            occupied.append(spawn)
            index = len(occupied) - 1
            loadout = self.parts_state.encounter_bot_loadout(tier, f"联邦{index}号", self.practice_geometry.hulls)
            loadout["paint"] = self.parts_state.random_bot_paint()
            yaw = practice_spawn_yaw(spawn)
            bot = PracticeBot(index, 1, loadout, spawn, yaw, yaw, {})
            self.practice_bots[index] = bot
            self.set_practice_bot_route(bot, index % 2)
            if index == BIO_BOT_COUNT:
                self.bio_spread_targets = self.biochemical_spread_targets()
                return
        raise ValueError("052 lacks clear biochemical spawn positions")

    def biochemical_spread_targets(self):
        geo = self.practice_geometry
        center = (self.map_width / 2, self.practice_spawn[1], self.map_width / 2)
        inward = angle_to(self.practice_spawn, center)
        targets = {}
        for bot, offset in zip(self.practice_bots.values(), (-85, 85, -45, 45, 0)):
            heading = inward + offset
            clearance = max(1.2, self.practice_hull(bot.index)[1][0])
            for adjustment in (0, -15, 15, -30, 30, -45, 45):
                angle = math.radians(heading + adjustment)
                for distance in (56, 44, 32, 20):
                    goal = (bot.position[0] + math.sin(angle) * distance, bot.position[1],
                            bot.position[2] + math.cos(angle) * distance)
                    if (all(3 <= coordinate <= self.map_width - 4 for coordinate in (goal[0], goal[2]))
                            and all(planar_distance(goal, other) >= 16 for other in targets.values())
                            and geo.clear_path(bot.position, goal, clearance)):
                        targets[bot.index] = goal
                        break
                if bot.index in targets:
                    break
            if bot.index not in targets:
                # An obstructed sector can still use an existing routed patrol waypoint.
                goals = sorted(bot.roam_patrol, key=lambda point: (
                    -min((planar_distance(point, other) for other in targets.values()), default=0),
                    abs(angle_delta(heading, angle_to(bot.position, point)))))
                targets[bot.index] = next(
                    (point for point in goals if geo.route(bot.position, point, clearance)), bot.position)
        return targets

    def biochemical_alive(self):
        counts = [0, 0]
        for _, camp, _, _ in self.practice_units():
            counts[camp - 1] += 1
        return tuple(counts)

    def send_biochemical_counts(self):
        for camp, count in enumerate(self.biochemical_alive(), 1):
            self.send(frame(57, 1, pb_uint(1, camp) + encode_report_fields({3: count})),
                      note="Biochemical surviving tanks")

    def send_biochemical_upgrade(self):
        stage = self.bio_forms[0]
        if stage == len(BIO_UPGRADE_PRICES):
            return
        item = (pb_uint(1, stage + 1) + pb_bytes(2, f"生化升级 {'ⅡⅢ'[stage]}")
                + pb_uint(3, 33) + pb_uint(4, 2) + pb_uint(5, BIO_UPGRADE_PRICES[stage]))
        self.send(frame(52, 2, pb_bytes(1, item)), note="Biochemical upgrade offer")

    def biochemical_loadout(self, index, stage):
        previous = self.practice_stats(index)
        standard = str(500 + (previous["tier"] - 1) * 3 + stage)
        mutated = self.parts_state.calculate_battle_loadout(standard, 0, (), {}, {})
        if str(mutated["shape"]) not in self.practice_geometry.hulls:
            raise ValueError("缺少生化车型")
        # Use the mutation form's configured shot interval and stats.
        mutated["prop"][40] = BIO_REACH * 100
        for key in ("name", "rank_level", "vip", "tank_id", "requested_mode"):
            if key in previous:
                mutated[key] = previous[key]
        mutated.update(type=0, paint=0, slots=0, stars=0, items=())
        return mutated

    def clear_biochemical_infection(self, target):
        self.bio_hits.pop(target, None)
        for buff in BIO_INFECTION_BUFFS:
            if target:
                self.clear_bot_visual(self.practice_bots[target], buff)
            else:
                self.clear_practice_hero_buff(buff)

    def transform_biochemical(self, index, stage, now, *, loadout=None):
        before = self.practice_stats(index)
        loadout = loadout or self.biochemical_loadout(index, stage)
        health = loadout["prop"][0]
        if stage:
            health = max(1, round(health * self.practice_health(index) / before["prop"][0]))
        self.bio_forms[index] = stage
        self.clear_biochemical_infection(index)
        self.bio_next_shot.setdefault(index, now)
        self.practice_burns = [row for row in self.practice_burns if index not in row[:2]]
        self.practice_projectiles = [row for row in self.practice_projectiles if row[0] != index]
        self.practice_crew_heals = [row for row in self.practice_crew_heals if row[1] != index]
        self.extinguish_practice_engine_fire(index)
        for group in tuple(self.practice_crew_effects.get(index, {})):
            self.remove_practice_crew_effect(index, group, now, sync=False)
        if index:
            bot = self.practice_bots[index]
            self.stop_practice_bot_flame(bot, now)
            bot.loadout = loadout
            bot.camp = 2
            bot.effects.clear()
            bot.path.clear()
            bot.navigation_goal = bot.aim_target = bot.combat_target = bot.cover_plan = None
            bot.retreat_target = bot.flank_target = bot.flag_role = None
            bot.velocity = bot.replan_at = 0
            bot.turret_command = None
        else:
            self.arena_loadout = loadout
            self.player_camp = 2
            self.practice_player_effects.clear()
            self.practice_player_damage.clear()
            for buff in tuple(self.practice_hero_buffs):
                self.clear_practice_hero_buff(buff)
            self.practice_pending_hit = self.practice_pending_flame_hit = self.practice_pending_artillery_hit = None
            self.practice_repair_started = None
            self.send(frame(56, 1), note="Disable carried items after conversion")
            self.send(frame(52, 3), note="Disable active crew button after conversion")
            self.send_biochemical_upgrade()

        self.practice_last_spotted.clear()
        command = 0 if not stage or stage < len(BIO_UPGRADE_PRICES) else 1
        body = (pb_bytes(1, f"practice-{self.camp_t0}") + pb_uint(2, index) + pb_uint(3, 2)
                + pb_uint(4, loadout["shape"]) + pb_uint(5, loadout["standard"]))
        # Upgrade completion hides the panel. While another tier is available,
        # the transformation event repopulates the existing choice panel.
        if command == 1:
            body += pb_uint(6, 0)
        self.send(frame(52, command, body), note="Biochemical model change")
        player_id = self.practice_bots[index].player_id if index else PRACTICE_PLAYER_ID
        players = [(0, PRACTICE_PLAYER_ID, self.player_camp)]
        players.extend((bot.index, bot.player_id, bot.camp) for bot in self.practice_bots.values())
        camps = b"".join(pb_bytes(1, pb_uint(1, idx) + pb_bytes(2, identifier)
                                   + pb_uint(3, camp) + pb_uint(4, int(idx in self.bio_forms)) + pb_uint(5, 0))
                        for idx, identifier, camp in players)
        self.send(frame(57, 4, camps), note="Biochemical camp change")
        if index == 0:
            self.send(frame(53, 1, encode_fight_properties(loadout["prop"])), note="Biochemical combat properties")
        else:
            props = pb_uint(1, index) + encode_fight_properties(loadout["prop"], field=2)
            self.send(frame(53, 3, props), note="Biochemical remote combat properties")
        self.practice_set_health(index, health)
        if index == 0:
            self.send_practice_player_damage(now)
        self.update_practice_report(player_id, {0: loadout["standard"]})
        self.send_biochemical_counts()

    def reserve_biochemical_shot(self, source, now):
        if now < self.bio_next_shot.get(source, 0):
            return False
        interval = self.practice_property(source, 2, now) / 1000
        self.bio_next_shot[source] = now + interval
        return True

    def apply_biochemical_contact(self, source, target, now, *, shot_reserved=False):
        if (source not in self.bio_forms or self.practice_camp(target) != 1
                or not self.practice_health(source) or not self.practice_health(target)):
            return False
        units = {index: position for index, _, position, _ in self.practice_units()}
        start, end = units[source], units[target]
        if planar_distance(start, end) > BIO_REACH or not self.practice_geometry.clear_path(start, end):
            return False
        before, expires, last_hit = self.bio_hits.get(target, (0, 0, -math.inf))
        if now - last_hit < BIO_TARGET_PULSE_SECONDS:
            return False
        if not shot_reserved and not self.reserve_biochemical_shot(source, now):
            return False
        heavy = len(BIO_INFECTION_BUFFS)
        if before == heavy:
            self.transform_biochemical(target, 0, now)
            self.rec.write(event="biochemical_infection", source=source, target=target, converted=True)
            return True

        progress = before if now < expires else 0
        count = min(heavy, progress + BIO_INFECTION_STEPS[self.bio_forms[source]])
        self.clear_biochemical_infection(target)
        if count == heavy:
            deadline = self.practice_battle_deadline or now + self.bio_duration
            self.bio_hits[target] = (count, math.inf, now)
            duration = max(1, deadline - now)
        else:
            duration = BIO_CONTACT_SECONDS
            self.bio_hits[target] = (count, now + duration, now)
        self.practice_set_effect(target, BIO_INFECTION_BUFFS[count - 1], source, duration, now)
        self.rec.write(event="biochemical_infection", source=source, target=target, stack=count)
        if count == heavy and target == 0:
            self.send(pkt_common_timing(5, "重度感染，再被命中就会变异", 3),
                      note="Biochemical heavy infection")
        return True

    def tick_biochemical_infection(self, now):
        for target, (_, deadline, _) in tuple(self.bio_hits.items()):
            if now >= deadline:
                self.clear_biochemical_infection(target)

    def run_biochemical_preparation(self):
        self.send_practice_player_damage()  # Movement is enabled by START_BATTLE. Weapons stay locked here.
        self.send(pkt_common_timing(5, "自由活动 10 秒，暂时不能攻击", BIO_FREE_MOVEMENT_SECONDS),
                  note="Biochemical free movement")
        self.send(pkt_common_timing(13, "", BIO_FREE_MOVEMENT_SECONDS), note="Biochemical infection countdown")
        previous = time.monotonic()
        deadline = previous + BIO_FREE_MOVEMENT_SECONDS
        while not self.connection_closed.is_set():
            now = time.monotonic()
            if now >= deadline:
                return True
            with self.practice_hit_lock:
                elapsed = min(0.25, now - previous)
                for bot in self.practice_bots.values():
                    self.move_practice_bot(bot, None, now, elapsed, bot.yaw,
                                           search_goal=self.bio_spread_targets[bot.index])
            previous = now
            self.connection_closed.wait(timeout=min(0.10, deadline - now))
        return False

    def biochemical_escape_goal(self, bot, enemies):
        geo = self.practice_geometry
        here = bot.position
        clearance = max(1.2, self.practice_hull(bot.index)[1][0])
        away = (angle_to(enemies[0][2], here) + (180 if enemies[0][0] < .1 else 0)) % 360
        companions = [other.navigation_goal or other.position for other in self.practice_bots.values()
                      if other.hp and other.camp == 1 and other.index != bot.index]
        candidates = []
        offsets = (0, 30, -30, 60, -60, 90, -90, 135, -135, 180)
        if bot.index % 2:
            offsets = tuple(-angle for angle in offsets)
        for offset in offsets:
            heading = math.radians(away + offset)
            for distance in (18, 32, 48):
                goal = (here[0] + math.sin(heading) * distance, here[1], here[2] + math.cos(heading) * distance)
                if (not all(3 <= coordinate <= self.map_width - 4 for coordinate in (goal[0], goal[2]))
                        or not geo.clear_path(goal, goal, clearance)):
                    continue
                midpoint = tuple((a + b) / 2 for a, b in zip(here, goal))
                room = min(planar_distance(goal, enemy[2]) for enemy in enemies)
                approach = min(planar_distance(midpoint, enemy[2]) for enemy in enemies)
                separation = min((planar_distance(goal, other) for other in companions), default=24)
                score = room + 0.4 * min(24, separation) + 0.2 * approach
                candidates.append((score, approach, room, goal))
        candidates.sort(key=lambda entry: entry[0], reverse=True)
        for _, approach, room, goal in candidates:
            if room > enemies[0][0] and approach >= enemies[0][0] - 2 and geo.clear_path(here, goal, clearance):
                return goal
        # When boxed in, look for a navigable way out without taking a first
        # step materially closer to the closest infected tank.
        for _, _, _, goal in candidates[:5]:
            path = geo.route(here, goal, clearance)
            step = next((point for point in path or () if planar_distance(here, point) > 1.5), None)
            if step and min(planar_distance(step, enemy[2]) for enemy in enemies) >= enemies[0][0] - 2:
                return goal
        return here

    def tick_biochemical_federal(self, bot, now, elapsed):
        bot.blind_wandering = 1010 in bot.effects
        enemies = []
        if not bot.blind_wandering:
            observers = tuple(self.practice_spotters(1))
            enemies = sorted((planar_distance(bot.position, position), index, position, yaw)
                             for index, camp, position, yaw in self.practice_units() if camp == 2
                             and any(self.practice_can_spot(observer, sight, index, position)
                                     for observer, sight in observers))
        if not enemies:
            goal = bot.navigation_goal if bot.combat_target is not None or bot.path else None
            bot.combat_target = None
            self.move_practice_bot(bot, None, now, elapsed, bot.yaw, search_goal=goal)
            self.turn_bot_turret(bot, bot.yaw, now, elapsed)
            return

        goal = bot.navigation_goal
        # Retreat as soon as an infected tank is spotted, even at cannon range.
        # If pinned at the map edge, poll for a new route while keeping the gun trained.
        if (goal is None or now >= bot.replan_at or bot.combat_target is None
                or (bot.path and min(planar_distance(goal, enemy[2]) for enemy in enemies) <= enemies[0][0])):
            goal = self.biochemical_escape_goal(bot, enemies)
        self.move_practice_bot(bot, None, now, elapsed, bot.yaw, search_goal=goal)
        attackable = [enemy for enemy in enemies if self.can_attack_practice_enemy(bot, enemy, now)]
        target = min(attackable or enemies)
        bot.combat_target = target[1]
        self.aim_and_fire_practice_bot(bot, target, now, elapsed, allow_fire=bool(attackable))


    def tick_biochemical_bot(self, bot, now, elapsed):
        opponents = [(planar_distance(bot.position, position), index, position, yaw)
                     for index, camp, position, yaw in self.practice_units() if camp == 1]
        enemy = min(opponents, default=None)
        if enemy is None:
            return
        distance, target, position, yaw = enemy
        bot.combat_target = target
        bot.blind_wandering = 1010 in bot.effects
        desired = angle_to(bot.position, self.practice_auto_aim_point(target, position, yaw))
        self.turn_bot_turret(bot, desired, now, elapsed)
        can_attack = (distance <= BIO_REACH and self.practice_geometry.clear_path(bot.position, position)
                      and not any(effect in bot.effects for effect in (1010,)))
        if not can_attack:
            self.move_practice_bot(bot, enemy, now, elapsed, bot.yaw)
            return
        bot.path.clear()
        bot.velocity = 0
        if abs(angle_delta(bot.turret, desired)) <= 10 and self.apply_biochemical_contact(bot.index, target, now):
            body = (pb_uint(1, bot.index) + pb_uint(2, target) + pb_bytes(3, encode_arena_position(position))
                    + pb_float(4, bot.turret) + pb_uint(5, BIO_AMMO) + pb_uint(6, 0))
            self.send(frame(52, 131, body), note="Biochemical close-range pulse")

    def purchase_biochemical_upgrade(self, body):
        with self.practice_hit_lock:
            stage = self.bio_forms.get(0)
            if (stage is None or stage >= len(BIO_UPGRADE_PRICES) or not self.arena_active.is_set()
                    or self.practice_finished.is_set() or not self.practice_player_hp
                    or 0 in self.biochemical_alive()
                    or time.monotonic() >= self.practice_battle_deadline):
                return
            try:
                if required_field(body, 1, 0) != stage + 1:
                    return
                loadout = self.biochemical_loadout(0, stage + 1)
                with self.parts_state.lock:
                    before = self.parts_state.balances
                    price = BIO_UPGRADE_PRICES[stage]
                    if before[1] < price:
                        raise ValueError("钻石不足")
                    self.parts_state.balances = (before[0], before[1] - price, before[2])
                    try:
                        self.parts_state.save()
                    except OSError:
                        self.parts_state.balances = before
                        raise
                self.transform_biochemical(0, stage + 1, time.monotonic(), loadout=loadout)
                if self.practice_room is not None:
                    try:
                        self.parts_state.send_balance_changes(before, self.practice_room.send)
                    except OSError:
                        pass
            except ValueError as exc:
                self.send(pkt_common_message(msg=str(exc)), note="Biochemical upgrade rejected")
            except OSError:
                self.send(pkt_common_message(msg="生化升级未能同步，请查看当前钻石和等级"),
                          note="Biochemical upgrade I/O error")


    def setup_encounter_bots(self, tier):
        geo = self.practice_geometry
        offsets = sorted(
            ((dx, dz) for dx in range(-60, 61, 3) for dz in range(-60, 61, 3)),
            key=lambda offset: offset[0] ** 2 + offset[1] ** 2,
        )
        occupied = [pair[0] for pair in self.map_sites]
        index = 0
        for camp, (anchor, alternative) in enumerate(self.map_sites, 1):
            spawns = [anchor]
            candidates = [alternative]
            candidates.extend(geo.point(anchor[0] + dx, anchor[2] + dz) for dx, dz in offsets
                              if all(3 <= coordinate <= geo.width - 4
                                     for coordinate in (anchor[0] + dx, anchor[2] + dz)))
            for point in candidates:
                if (all(planar_distance(point, other) >= ENCOUNTER_SPAWN_SPACING for other in occupied)
                        and geo.clear_path(point, anchor, 2.0)):
                    spawns.append(point)
                    occupied.append(point)
                    if len(spawns) == ENCOUNTER_TEAM_SIZE:
                        break
            if len(spawns) != ENCOUNTER_TEAM_SIZE:
                raise ValueError(f"Not enough encounter spawn positions for camp {camp}")
            for number, spawn in enumerate(spawns[int(camp == 1):], 1):
                index += 1
                name = f"{'友方' if camp == 1 else '敌方'}{number}号"
                loadout = self.parts_state.encounter_bot_loadout(tier, name, geo.hulls)
                loadout["prop"][2] *= 2
                yaw = practice_spawn_yaw(spawn, self.map_width)
                bot = PracticeBot(index, camp, loadout, spawn, yaw, yaw, {})
                self.practice_bots[index] = bot
                self.set_practice_bot_route(bot, number - 1)

    def capture_extra_spawn(self, anchor):
        geo = self.practice_geometry
        occupied = [self.practice_spawn, *(bot.spawn for bot in self.practice_bots.values())]
        scan_radius = 36 if self.capture_team_size == 7 else 24
        offsets = sorted(((dx, dz) for dx in range(-scan_radius, scan_radius + 1, 3)
                          for dz in range(-scan_radius, scan_radius + 1, 3)),
                         key=lambda offset: offset[0] ** 2 + offset[1] ** 2)
        for dx, dz in offsets:
            x, z = anchor[0] + dx, anchor[2] + dz
            if not all(3 <= coordinate <= self.map_width - 4 for coordinate in (x, z)):
                continue
            if self.map_sites:
                point = geo.point(x, z)
            else:
                point = (x, anchor[1], z)
            if (all(planar_distance(point, other) >= 6 for other in occupied)
                    and geo.clear_path(point, anchor, 2.0)):
                return point
        raise ValueError(f"Not enough {self.capture_team_size}v{self.capture_team_size} spawn positions near the camp anchor")

    def bot_spawn_near(self, anchor, side):
        if side == 0 and self.practice_geometry.clear_path(anchor, anchor, 1.2):
            return anchor
        radians = math.radians(practice_spawn_yaw(anchor))
        for shift in (8, 12, 16):
            for sign in (side or 1, -(side or 1)):
                point = (anchor[0] + shift * sign * math.cos(radians), anchor[1],
                         anchor[2] - shift * sign * math.sin(radians))
                if (self.practice_geometry.clear_path(point, point, 1.2)
                        and all(planar_distance(point, other.spawn) > 5 for other in self.practice_bots.values())):
                    return point
        raise ValueError("No unblocked practice spawn near the camp anchor")

    def set_practice_bot_route(self, bot, lane):
        bot.patrol_phase = None
        bot.support_refresh = bot.turret_refresh = 0.0
        if self.map_rule == "encounter":
            if not bot.roam_patrol or bot.roam_lane != lane:
                bot.roam_patrol = self.encounter_patrol_route(bot, lane)
            bot.roam_lane = lane
            bot.roam_entry = [bot.roam_patrol[0]]
            bot.roam_goal = None
            bot.roam_goal_until = 0
            bot.patrol_phase = "encounter"
            return
        if self.map_sites:
            bot.roam_lane = lane
            loop = self.map_patrol if lane else self.map_patrol[::-1]
            i = min(range(len(loop)), key=lambda j: planar_distance(bot.spawn, loop[j]))
            bot.roam_patrol = loop
            bot.roam_entry = [loop[i],loop[(i+1)%len(loop)]]
            bot.roam_goal = None
            bot.roam_goal_until = 0
            return
        side = min(range(len(PRACTICE_SPAWNS_052)), key=lambda i: planar_distance(bot.spawn, PRACTICE_SPAWNS_052[i]))
        height = bot.spawn[1]
        bot.roam_lane = lane
        bot.roam_entry = [(x, height, z) for x, z in BOT_ENTRY_ROUTES_052[side][lane]]
        loop = tuple((x, height, z) for x, z in BOT_PATROL_ROUTES_052[lane])
        bot.roam_patrol = loop if random.randrange(2) else loop[::-1]
        bot.roam_goal = None
        bot.roam_goal_until = 0
        self.rec.write(event="practice_bot_route", index=bot.index, camp=bot.camp,
                       lane=lane, entry=bot.roam_entry, patrol=bot.roam_patrol)

    def encounter_patrol_route(self, bot, lane):
        geo = self.practice_geometry
        start = self.map_sites[bot.camp - 1][0]
        enemy = self.map_sites[2 - bot.camp][0]
        heading = math.radians(angle_to(start, enemy))
        forward_x, forward_z = math.sin(heading), math.cos(heading)
        x, z = self.encounter_patrol_center
        clearance = max(0.8, geo.hulls[str(bot.loadout["shape"])][1][0])
        lateral = (lane - 3) * 17
        route = []
        for forward, offset in ((2, 0), (36, 5), (58, -5)):
            choices = (geo.point(x + forward_x * (forward + step) + forward_z * (lateral + offset + drift),
                                 z + forward_z * (forward + step) - forward_x * (lateral + offset + drift))
                       for step in (0, 8, -8, 16, -16, 24, -24)
                       for drift in (0, 6, -6, 12, -12, 18, -18, 24, -24))
            previous = route[-1] if route else bot.spawn
            for point in choices:
                if planar_distance(previous, point) < 12 or not geo.clear_path(point, point, clearance):
                    continue
                path = ([point] if geo.clear_path(previous, point, clearance)
                        else geo.route(previous, point, clearance))
                if path and planar_distance(path[-1], point) <= 5:
                    route.append(path[-1])
                    break
        if not route:
            return tuple(sorted(self.map_patrol, key=lambda point: planar_distance(point, enemy)))
        return tuple(route)

    def send_bot_appear(self, bot):
        data = bot.loadout
        x, height, z = bot.position
        self.send(pkt_arena_appear(index=bot.index, camp=bot.camp, name=data["name"],
                                   shape_id=data["shape"], std_tank_id=data["standard"], hp=bot.hp,
                                   x=x, y=z, z=height, orientation=(bot.yaw + PRACTICE_SPAWN_ROOT_OFFSET) % 360,
                                   coating_id=data["paint"], slot_count=data["slots"],
                                   stars=data["stars"], parts=data["parts"],
                                   properties=data["prop"]),
                  note="Practice bot APPEAR")

    def practice_units(self, *, include_wrecks=False):
        if self.practice_player_hp or (include_wrecks and 0 in self.practice_last_death):
            yield 0, self.player_camp, self.practice_player_position, self.practice_player_yaw
        for bot in self.practice_bots.values():
            if bot.hp or (include_wrecks and bot.index in self.practice_last_death):
                yield bot.index, bot.camp, bot.position, bot.yaw

    def practice_effects(self, index):
        return self.practice_player_effects if index == 0 else self.practice_bots[index].effects

    def practice_stats(self, index):
        return self.arena_loadout if index == 0 else self.practice_bots[index].loadout

    def practice_health(self, index):
        return self.practice_bots[index].hp if index else self.practice_player_hp

    def practice_crew_modifier(self, index, prop, now):
        return sum(mods.get(prop, 0) for end, _, mods in self.practice_crew_effects.get(index, {}).values()
                   if end > now)

    def practice_property(self, index, prop, now):
        base = self.practice_stats(index)["prop"].get(prop, 0)
        modifier = self.practice_crew_modifier(index, 2 if prop == 38 else prop, now)
        if prop == 18 and self.practice_effects(index).get(SLOW_SHELL_ITEM, 0) > now:
            modifier_scale = 0.25
        else:
            modifier_scale = 1
        return max(0, round(base * (10000 + modifier) * modifier_scale / 10000))

    def practice_set_health(self, index, hp):
        if index:
            bot = self.practice_bots[index]
            healed = hp - bot.hp
            bot.hp = hp
            if healed > 0:
                # TSM_ARENA_INCHP shows the actual received healing above a remote tank.
                self.send(frame(52, 142, pb_uint(1, index) + pb_uint(2, healed)),
                          note="Practice remote healing number")
            packet = frame(52, 148, pb_uint(1, index) + pb_uint(2, hp))
        else:
            self.practice_player_hp = hp
            packet = frame(52, 140, pb_uint(1, hp))
        self.send(packet, note="Practice crew skill HP")

    def practice_crew_properties_changed(self, index, previous_max, now):
        maximum = self.practice_property(index, 0, now)
        if index == 0:
            self.send_practice_player_damage(now)
        elif maximum != previous_max:
            self.send(frame(53, 3, pb_uint(1, index) + encode_fight_properties({0: maximum}, field=2)),
                      note="Practice crew max HP")
        health = self.practice_health(index)
        if health and maximum != previous_max:
            self.practice_set_health(index, min(maximum, health + max(0, maximum - previous_max)))

    def remove_practice_crew_effect(self, index, group, now, sync=True):
        effects = self.practice_crew_effects.get(index, {})
        effect = effects.pop(group, None)
        if effect is None:
            return
        _, buff, mods = effect
        if index:
            self.clear_bot_visual(self.practice_bots[index], buff)
        else:
            self.clear_practice_hero_buff(buff)
        if group == "stealth" and sync:
            self.send_practice_camouflage(index, False)
        if sync and mods:
            # The old boost still affected the HP cap until this update was sent.
            previous_max = self.practice_property(index, 0, now)
            if 0 in mods:
                previous_max += round(self.practice_stats(index)["prop"][0] * mods[0] / 10000)
            self.practice_crew_properties_changed(index, previous_max, now)
            if index == 0 and 2 in mods:
                self.sync_magazine_reload(now)

    def add_practice_crew_effect(self, index, group, buff, duration, mods, source, now):
        maximum = self.practice_property(index, 0, now)
        old_reload = self.practice_crew_modifier(index, 2, now)
        self.remove_practice_crew_effect(index, group, now, sync=False)
        self.practice_crew_effects.setdefault(index, {})[group] = (now + duration, buff, mods)
        self.practice_set_effect(index, buff, source, duration, now)
        if mods:
            self.practice_crew_properties_changed(index, maximum, now)
        if 2 in mods:
            ratio = max(1000, 10000 + self.practice_crew_modifier(index, 2, now)) / max(1000, 10000 + old_reload)
            if index:
                bot = self.practice_bots[index]
                if bot.next_fire > now:
                    bot.next_fire = now + (bot.next_fire - now) * ratio
                if bot.loadout["magazine"] and bot.reload_at > now:
                    bot.reload_at = now + (bot.reload_at - now) * ratio
            else:
                self.sync_magazine_reload(now)

    def send_practice_commander_skill(self, now=None):
        commander = (self.arena_loadout or {}).get("commander")
        if commander:
            skill, level = commander
            icon = practice_crew_catalog()["active"][str(skill)][level - 1][0]
            remaining = self.practice_crew_ready.get((0, "commander"), 0) - (time.monotonic() if now is None else now)
            # ArenaGood adds curcd to its elapsed time. A nonzero value marks a cooling-down skill.
            cooldown_ms = COMMANDER_SKILL_COOLDOWN * 1000
            elapsed_ms = max(1, cooldown_ms - round(remaining * 1000)) if remaining > 0 else 0
            values = (skill, 0, level, cooldown_ms, icon, elapsed_ms)
            unit = b"".join(pb_uint(field, value) for field, value in enumerate(values, 1))
            self.send(frame(52, 3, pb_bytes(1, unit)), note="Practice commander skill button")

    def request_practice_commander_skill(self, body):
        try:
            skill, index, level = (required_field(body, field, 0) for field in (1, 2, 3))
        except ValueError:
            return
        with self.practice_hit_lock:
            if (self.arena_active.is_set() and self.arena_loadout and index == 0
                    and self.arena_loadout.get("commander") == (skill, level)):
                now = time.monotonic()
                self.cast_practice_commander_skill(0, now)
                self.send_practice_commander_skill(now)

    def show_practice_member_skill(self, index, skill, level):
        member = self.practice_stats(index).get("crew_skill_members", {}).get(skill)
        if member is None:
            return
        # TSM_ARENA_VIEW_MENBER_SKILL: scene index, standard member ID,
        # standard skill ID and effective skill level.
        body = pb_uint(1, index) + pb_uint(2, member) + pb_uint(3, skill) + pb_uint(4, level)
        self.send(frame(52, 149, body), note="Practice member skill activated")

    def cast_practice_commander_skill(self, index, now):
        commander = self.practice_stats(index).get("commander")
        key = (index, "commander")
        if not commander or not self.practice_health(index) or now < self.practice_crew_ready.get(key, 0):
            return
        skill, level = commander
        icon, buff, share, duration, modifiers = practice_crew_catalog()["active"][str(skill)][level - 1]
        mods = {int(prop): value for prop, value in modifiers.items()}
        group = COMMANDER_CATEGORIES[icon - 468]
        self.practice_crew_ready[key] = now + COMMANDER_SKILL_COOLDOWN
        self.add_practice_crew_effect(index, group, buff, duration / 1000, mods, index, now)
        camp = self.practice_camp(index)
        if share:
            shared_mods = {prop: round(value * 0.3) for prop, value in mods.items()}
            for ally, team, _, _ in self.practice_units():
                if ally != index and team == camp:
                    self.add_practice_crew_effect(ally, group, share, duration / 1000, shared_mods, index, now)
        if icon in (474, 475):
            self.add_practice_crew_effect(index, "stealth", 20000, 12, {}, index, now)
            self.send_practice_camouflage(index, True)
        self.show_practice_member_skill(index, skill, level)
        self.rec.write(event="practice_commander_skill", index=index, skill=skill, level=level)

    def trigger_practice_crew(self, index, rows, now):
        if not self.practice_health(index):
            return
        rules = practice_crew_catalog()["passive"]
        stats = self.practice_stats(index)
        for skill, level in stats.get("crew_passives", {}).items():
            group = rows.get(skill)
            if group is None:
                continue
            buff, duration, chance, value, cooldown = rules[str(skill)][level - 1]
            key = (index, group)
            if now < self.practice_crew_ready.get(key, 0) or random.randrange(10000) >= chance:
                continue
            if group == "guard":
                cooldown = 12000
            if cooldown:
                self.practice_crew_ready[key] = now + cooldown / 1000
            if group in ("heal", "regen"):
                amount = self.practice_property(index, 0, now) * value // 10000
                if group == "heal":
                    self.practice_heal_crew(index, amount, now)
                else:
                    self.practice_crew_heals = [row for row in self.practice_crew_heals if row[1] != index]
                    self.practice_crew_heals.extend((now + tick, index, amount * tick // 6 - amount * (tick - 1) // 6)
                                                    for tick in range(1, 7))
            mod = CREW_MODIFIER.get(group)
            mods = {mod: -value if group in ("guard", "reload") else value} if mod is not None else {}
            if group == "accuracy":
                mods = {"accuracy": value}
            elif group == "aim":
                mods = {22: -10000, 23: -10000, 24: -10000}
            self.add_practice_crew_effect(index, "crew_" + group, buff, duration / 1000, mods, index, now)
            self.show_practice_member_skill(index, skill, level)
            self.rec.write(event="practice_crew_skill", index=index, skill=skill, level=level, buff=buff)

    def practice_heal_crew(self, index, amount, now):
        health = self.practice_health(index)
        if health and amount > 0:
            self.practice_set_health(index, min(self.practice_property(index, 0, now), health + amount))

    def resolve_practice_shell(self, source, target, plate, ammo, now, *, flame=False):
        bot = self.practice_bots.get(target)
        protected_until = bot.invincible_until if bot else self.practice_invincible_until
        if now < protected_until:
            return
        target_effects = self.practice_crew_effects.get(target, {})
        target_stats = self.practice_stats(target)
        props = target_stats["prop"]
        bounce = target_effects.get("crew_bounce")
        guaranteed = bool(bounce and bounce[0] > now)
        ricochet = max(0, min(10000, props.get(9 + plate, 0) + self.practice_crew_modifier(target, 11, now)))
        if ammo == 0 and not flame and (guaranteed or (ricochet > 0 and random.randrange(10000) < ricochet)):
            if guaranteed:
                self.remove_practice_crew_effect(target, "crew_bounce", now)
            else:
                self.trigger_practice_crew(target, CREW_HIT_SKILLS, now)
            self.send(frame(52, 146, pb_uint(1, target) + pb_uint(2, PRACTICE_RICOCHET_EFFECT)),
                      note="Practice ricochet")
            self.rec.write(event="practice_crew_ricochet", source=source, target=target, plate=plate,
                           skill="pioneer" if guaranteed else "armor")
            return
        effects = self.practice_effects(target)
        if ammo == 1101:
            if not any(index == target for _, index, _, _ in self.practice_burns):
                duration = self.practice_crew_duration(target, 3, 5)
                self.practice_burns.extend((source, target, now + tick, props[0] * tick // 25 - props[0] * (tick - 1) // 25)
                                           for tick in range(1, math.floor(duration) + 1))
                self.practice_set_effect(target, 40, source, duration, now)
            self.trigger_practice_crew(target, CREW_HIT_SKILLS, now)
            return
        reduction = 90 if 1100 in effects else 20 * sum(key in effects for key in (1040, 1041, 1042))
        armor = max(0, props[3 + plate] * (100 - reduction) // 100)
        attack = self.practice_property(source, 1, now)
        percent = {SLOW_SHELL_ITEM: 30, 1010: 15, 1020: 30, 1030: 30, 1050: 80, 1100: 15, 1102: 65}.get(ammo, 100)
        attacker_stats = self.practice_stats(source)
        tier = attacker_stats["tier"]
        penetration = attacker_stats["penetration"]
        target_tier = target_stats["tier"]
        armor_percent_by_tier = (100, 100, 95, 90, 85, 80, 70, 60)
        armor_percent = armor_percent_by_tier[target_tier] if 1 <= target_tier <= 7 else 100
        scaled_armor = armor * armor_percent
        denominator = 10000 * penetration
        if denominator > 0:
            numerator = attack * (denominator - scaled_armor)
            base_damage = max(1, (2 * numerator + denominator) // (2 * denominator))
        else:
            base_damage = 1 if armor else max(1, attack)
        damage = max(1, base_damage * percent // 100)
        if self.practice_barrel_damaged(source, now):
            damage = max(1, damage * 70 // 100)
        self.rec.write(event="practice_shell_hit", source=source, target=target, plate=plate, armor=armor,
                       formula_armor=scaled_armor / 100, target_tier=target_tier,
                       armor_reduction=scaled_armor / denominator if denominator > 0 else None, penetration=penetration,
                       attack=attack, ammo=ammo, tier=tier, damage=damage)
        if not self.apply_practice_damage(source, target, damage, now):
            return
        self.trigger_practice_crew(target, CREW_HIT_SKILLS, now)
        if ammo in (SLOW_SHELL_ITEM, 1010, 1020, 1030, 1040, 1100):
            duration, buff = {SLOW_SHELL_ITEM: (5, 11), 1010: (5, 12), 1020: (4, 13),
                              1030: (5, 14), 1040: (30, 15), 1100: (6, 15)}[ammo]
            key = ammo
            if ammo == 1040:
                key = next((key for key in range(1040, 1043) if key not in effects),
                           min(range(1040, 1043), key=lambda key: effects.get(key, 0)))
            effects[key] = now + duration
            self.practice_set_effect(target, buff, source, duration, now)
            if target == 0:
                self.send_practice_player_damage()
        if not flame and ammo == 0:
            self.roll_practice_injury(source, target, now)

    def practice_set_effect(self, target, buff, source, duration, now):
        if target == 0:
            self.show_practice_hero_buff(buff, source, duration, now)
        else:
            bot = self.practice_bots[target]
            # The client keeps stopped particle IDs for the rest of this match.
            # Refresh an active effect in place, but never reuse an expired ID.
            previous = bot.visuals.get(buff)
            if previous and previous[1] <= now:
                self.clear_bot_visual(bot, buff)
                previous = None
            if previous:
                instance = previous[0]
            else:
                self.practice_buff_serial += 1
                instance = self.practice_buff_serial
                self.send(frame(55, 6, pb_uint(1, target) + pb_bytes(2, pb_uint(1, instance) + pb_uint(2, buff))),
                          note="Practice bot buff")
            bot.visuals[buff] = (instance, now + duration)

    def start_practice_engine_fire(self, source, target, now):
        stats = self.practice_stats(target)
        duration = self.practice_crew_duration(target, 3, ENGINE_FIRE_SECONDS)
        maximum = stats["prop"][0]
        prior_damage = 0
        for tick in range(1, math.ceil(duration) + 1):
            elapsed = min(tick, duration)
            total = round(maximum * ENGINE_FIRE_PERCENT_PER_SECOND * elapsed / 100)
            self.practice_engine_fires.append((source, target, now + elapsed, total - prior_damage))
            prior_damage = total
        self.send(frame(52, 146, pb_uint(1, target) + pb_uint(2, ENGINE_FIRE_EFFECT)),
                  note="Practice engine fire")
        self.practice_set_effect(target, ENGINE_FIRE_BUFF, source, duration, now)
        self.rec.write(event="practice_engine_fire", source=source, target=target,
                       chance=stats["prop"][15], duration=duration, total_damage=prior_damage)

    def extinguish_practice_engine_fire(self, target):
        self.practice_engine_fires = [fire for fire in self.practice_engine_fires if fire[1] != target]
        if target:
            self.clear_bot_visual(self.practice_bots[target], ENGINE_FIRE_BUFF)
        else:
            self.clear_practice_hero_buff(ENGINE_FIRE_BUFF)

    def roll_practice_injury(self, source, target, now):
        stats = self.practice_stats(target)
        props = stats["prop"]
        effects = self.practice_bots[target].effects if target else self.practice_player_damage
        injured = []
        component_active = any(effects.get(effect, 0) > now for effect in (2, 3))
        engine_on_fire = any(index == target and due > now
                             for _, index, due, _ in self.practice_engine_fires)
        if not component_active and not engine_on_fire:
            # Keep the vehicle's existing roll rates. If several rolls pass,
            # choose one result so none of the components always takes priority.
            candidates = [effect for effect, rate in ((2, props[14]), (3, props[16]),
                                                       (ENGINE_FIRE_EFFECT, props[15]))
                          if rate and random.randrange(10000) < rate]
            if candidates:
                effect = random.choice(candidates)
                if effect == ENGINE_FIRE_EFFECT:
                    self.start_practice_engine_fire(source, target, now)
                else:
                    injured.append(effect)
        crew = ((0, 6), (1, 8), (2, 7))
        crew_injured = any(effects.get(effect, 0) > now for _, effect in crew)
        if not crew_injured:
            roles = [effect for role, effect in crew if role in stats["crew_roles"]]
            if roles and random.randrange(10000) < PRACTICE_CREW_INJURY_CHANCE:
                injured.append(random.choice(roles))
        for effect in injured:
            kind = {2: 1, 3: 2}.get(effect, 4)
            base_duration = PRACTICE_TRACK_BREAK_DURATION if effect == 3 else PRACTICE_DAMAGE_DURATION
            duration = self.practice_crew_duration(target, kind, base_duration)
            effects[effect] = now + duration
            self.send(frame(52, 146, pb_uint(1, target) + pb_uint(2, effect)), note="Practice damage effect")
            self.practice_set_effect(target, PRACTICE_INJURY_BUFFS[effect], source, duration, now)
            if effect == 3:
                self.rec.write(event="practice_track_broken", source=source, target=target,
                               chance=props[16], duration=duration)
        if injured and target == 0:
            self.send_practice_player_damage()

    def team_kills(self):
        return tuple((self.practice_kills if c == self.player_camp else 0) +
                     sum(b.kills for b in self.practice_bots.values() if b.camp == c) for c in self.camps)

    def team_damage(self):
        return tuple((self.practice_damage_done if c == self.player_camp else 0) +
                     sum(b.damage for b in self.practice_bots.values() if b.camp == c) for c in self.camps)

    def practice_crew_duration(self, index, kind, duration):
        resistance = self.practice_stats(index).get("crew_resistances", {}).get(kind, 0)
        return max(0.1, duration * (10000 - resistance) / 10000)

    def apply_practice_damage(self, source, target, amount, now, burning=False):
        victim = self.practice_bots.get(target)
        attacker = self.practice_bots.get(source)
        health = victim.hp if victim else self.practice_player_hp
        protected = victim.invincible_until if victim else self.practice_invincible_until
        if health <= 0 or now < protected or amount <= 0:
            return False
        if not burning:
            self.record_practice_engagement(source, target, now)
        amount = max(1, round(amount * (10000 + self.practice_crew_modifier(target, "damage_taken", now)) / 10000))
        damage = min(amount, health)
        health -= damage
        if victim:
            victim.hp = health
            victim.received += damage
        else:
            self.practice_player_hp = health
            self.practice_damage_taken += damage
        if attacker:
            attacker.damage += damage
        else:
            self.practice_damage_done += damage
        if burning:
            self.send(frame(52, 143, pb_uint(1, target) + pb_uint(2, damage)), note="Practice burn tick")
        else:
            self.send(frame(52, 141, pb_uint(1, source) + pb_uint(2, target)
                            + pb_uint(3, damage) + pb_uint(4, 0)), note="Practice shell collision")
        self.send(frame(52, 148, pb_uint(1, target) + pb_uint(2, health)) if victim
                  else frame(52, 140, pb_uint(1, health)), note="Practice HP")
        attacker_id = attacker.player_id if attacker else PRACTICE_PLAYER_ID
        total = attacker.damage if attacker else self.practice_damage_done
        if health:
            self.update_practice_report(attacker_id, {4: total})
            return True
        self.practice_last_death[target] = now
        if self.map_mode == BIOCHEMICAL_ENTRY:
            self.clear_biochemical_infection(target)
        self.practice_engagements.pop(target, None)
        for pair in tuple(self.close_duels):
            if target in pair:
                del self.close_duels[pair]
        self.team_contacts.pop(target, None)
        for group in tuple(self.practice_crew_effects.get(target, {})):
            self.remove_practice_crew_effect(target, group, now, sync=False)
        self.break_practice_stealth_locked(target, now, destroyed=True)
        self.practice_crew_heals = [row for row in self.practice_crew_heals if row[1] != target]
        if attacker:
            attacker.kills += 1
        else:
            self.practice_kills += 1
        kills = attacker.kills if attacker else self.practice_kills
        camp = self.practice_camp(source)
        if victim:
            self.stop_practice_bot_flame(victim, now)
            victim.deaths += 1
            victim.respawn_at = None if self.map_mode == BIOCHEMICAL_ENTRY else now + PRACTICE_RESPAWN_SECONDS
            victim.repairs.clear()
            self.clear_bot_visual(victim, 40)
        else:
            self.practice_deaths += 1
            self.clear_practice_hero_buff(40)
            self.practice_respawn_at = None if self.map_mode == BIOCHEMICAL_ENTRY else now + PRACTICE_RESPAWN_SECONDS
            self.practice_repair_started = None
            self.clear_practice_hero_buff(REPAIR_KIT_BUFF)
            if self.practice_player_effects.pop(REFINED_FUEL_ITEM, None) is not None:
                self.clear_practice_hero_buff(REFINED_FUEL_BUFF)
                self.send_practice_player_damage(now)
            self.practice_pending_hit = None
            self.practice_pending_flame_hit = None
        victim_id = victim.player_id if victim else PRACTICE_PLAYER_ID
        deaths = victim.deaths if victim else self.practice_deaths
        self.practice_burns = [burn for burn in self.practice_burns if burn[1] != target]
        self.extinguish_practice_engine_fire(target)
        self.update_practice_report(victim_id, {7: deaths})
        self.update_practice_report(attacker_id, {4: total, 3: kills})
        if self.map_mode == BIOCHEMICAL_ENTRY:
            self.send_biochemical_counts()
        else:
            self.send(frame(57, 1, pb_uint(1, camp) + encode_report_fields({3: self.team_kills()[camp - 1]})),
                      note="Practice team score")
        self.update_practice_killer(source, target)
        self.send(frame(52, 144, pb_uint(1, target)), note="Practice destroyed")
        if target == 0 and self.map_mode != BIOCHEMICAL_ENTRY:
            self.send_practice_revive_options()
        self.send_practice_kill_announcement(source, target, camp)
        self.trigger_practice_crew(source, CREW_KILL_SKILLS, now)
        return False

    def send_practice_kill_announcement(self, source, target, camp):
        participants = (source, target)
        stats = [self.practice_stats(index) for index in participants]
        names = [data["name"].replace("[", "［").replace("]", "］") for data in stats]
        levels = [data["rank_level"] for data in stats]
        msg = f"{names[0]}[level={levels[0]}][level={levels[1]}]{names[1]}"
        self.send(pkt_common_message(2 if camp == self.player_camp else 3, msg),
                  note="Practice kill announcement")

    def update_practice_killer(self, source, target):
        if target == 0 and self.practice_camp(source) != 1:
            if source == self.practice_killer_index:
                return
            self.practice_killer_index = source
            player_id, scene_index = self.practice_bots[source].player_id, source
        elif source == 0 and target == self.practice_killer_index:
            self.practice_killer_index = None
            # The client casts this unsigned field to int; -1 restores the previous icon.
            player_id, scene_index = "", 0xffffffff
        else:
            return
        self.send(frame(57, 3, pb_bytes(1, player_id) + pb_uint(2, scene_index)),
                  note="Practice minimap killer")

    def send_practice_revive_options(self):
        with self.parts_state.lock:
            limit = VIP_BENEFITS[self.parts_state.vip_level()][2]
            remaining = max(0, limit - self.parts_state.vip_revives_used(self.parts_state.vip_day()))
        self.send(frame(52, 147, pb_uint(1, 0) + pb_uint(2, PRACTICE_RESPAWN_SECONDS)
                        + pb_uint(3, remaining) + pb_uint(4, limit)), note="Practice revive options")



    def update_practice_target(self):
        previous = time.monotonic()
        refresh_report_at = previous + 1
        start = self.practice_battle_deadline - self.practice_duration
        # Retire Way_2 before the legacy two-second tween re-enables its empty background.
        clear_start_at = start + 1.5
        sites = [] if self.map_mode == BIOCHEMICAL_ENTRY else random.sample(random.choice(self.drop_pairs), 2)
        flights = [(start + self.practice_duration * n / 3, (x, self.practice_geometry.point(x,z)[1]+1.15 if self.map_sites else 1.25, z), n)
                   for n, (x, z) in enumerate(sites, 1)]
        plane_sent = False
        try:
            while self.arena_active.is_set():
                with self.practice_hit_lock:
                    if not self.arena_active.is_set():
                        return
                    now = time.monotonic()
                    if now >= clear_start_at:
                        self.send(pkt_common_cancel(5), note="Clear battle start announcement")
                        self.send(pkt_common_cancel(4), note="Clear countdown backdrop")
                        clear_start_at = math.inf
                    elapsed = min(0.25, now - previous)
                    previous = now
                    if self.practice_respawn_at is not None and now >= self.practice_respawn_at:
                        self.revive_practice_player()
                    self.tick_practice_effects(now)
                    self.tick_practice_projectiles(now, elapsed)
                    self.update_practice_flag_orders(now)
                    self.drop_candidates.clear()
                    for bot in self.practice_bots.values():
                        self.tick_practice_bot(bot, now, elapsed)
                    self.drop_runners = {camp: choice[1] for camp, choice in self.drop_candidates.items()}
                    self.update_practice_visibility(now)
                    bio_finished = self.map_mode == BIOCHEMICAL_ENTRY and 0 in self.biochemical_alive()
                    if bio_finished or self.update_practice_capture(now) is not None:
                        self.arena_active.clear()
                        self.practice_finished.set()
                        return
                    if now >= refresh_report_at:
                        self.update_practice_report(PRACTICE_PLAYER_ID, {4: self.practice_damage_done})
                        refresh_report_at = now + 1
                    if self.practice_drop_lands is not None and now >= self.practice_drop_lands + 58:
                        if not self.practice_drop_claimed:
                            self.send(frame(52, 112, pb_uint(1, self.practice_drop_index)), note="Expired supply")
                        self.practice_drop_lands = None
                    if flights:
                        drop_at, site, wave = flights[0]
                        if not plane_sent and now >= drop_at - PRACTICE_AIR_FLY_MS / 2000:
                            self.send_practice_plane(site, wave)
                            plane_sent = True
                        if now >= drop_at:
                            self.practice_drop_index = PRACTICE_DROP_INDEX + wave - 1
                            self.practice_drop_site = site
                            self.practice_drop_claimed = False
                            self.spawn_practice_drop(now)
                            flights.pop(0)
                            plane_sent = False
                time.sleep(0.10)
        except OSError:
            pass

    def tick_practice_effects(self, now):
        for key, shots in tuple(self.practice_artillery_pending.items()):
            pending = [shot for shot in shots if shot[0] > now]
            if pending:
                self.practice_artillery_pending[key] = pending
            else:
                del self.practice_artillery_pending[key]
        for index, effects in self.practice_crew_effects.items():
            for group, (end, _, _) in tuple(effects.items()):
                if end <= now:
                    self.remove_practice_crew_effect(index, group, now)
        due = [row for row in self.practice_crew_heals if row[0] <= now]
        self.practice_crew_heals = [row for row in self.practice_crew_heals if row[0] > now]
        for _, index, amount in due:
            self.practice_heal_crew(index, amount, now)
        self.tick_practice_repair(now)
        self.expire_practice_hero_buffs(now)
        self.restore_flame_energy(now)
        self.finish_magazine_reload(now)
        expired = [key for key, end in self.practice_player_effects.items() if end <= now]
        for key in expired:
            del self.practice_player_effects[key]
        if CAMO_NET_ITEM in expired:
            self.send_practice_camouflage(0, False)
        active = {effect: end for effect, end in self.practice_player_damage.items() if end > now}
        if active != self.practice_player_damage or any(key != CAMO_NET_ITEM for key in expired):
            self.practice_player_damage = active
            self.send_practice_player_damage()
        ready = [burn for burn in self.practice_burns if burn[2] <= now]
        self.practice_burns = [burn for burn in self.practice_burns if burn[2] > now]
        engine_ready = [fire for fire in self.practice_engine_fires if fire[2] <= now]
        self.practice_engine_fires = [fire for fire in self.practice_engine_fires if fire[2] > now]
        for source, target, _, amount in sorted(ready + engine_ready, key=lambda event: event[2]):
            self.apply_practice_damage(source, target, amount, now, burning=True)
        self.tick_practice_mines(now)
        if self.map_mode == BIOCHEMICAL_ENTRY and self.bio_hits:
            self.tick_biochemical_infection(now)

    def tick_practice_bot(self, bot, now, elapsed):
        if bot.flame_stop_retry_at and now >= bot.flame_stop_retry_at:
            bot.flame_stop_retry_at = 0.0
            self.send_practice_bot_flame_stop(bot)
        if not bot.hp:
            if bot.respawn_at and now >= bot.respawn_at:
                self.revive_practice_bot(bot, now)
            return
        hidden = 2040 in bot.effects
        bot.effects = {effect: end for effect, end in bot.effects.items() if end > now}
        if hidden and 2040 not in bot.effects:
            self.send_bot_camouflage(bot, False)
        for buff, (_, end) in tuple(bot.visuals.items()):
            if end <= now:
                self.clear_bot_visual(bot, buff)
        ready = [amount for at, amount in bot.repairs if at <= now]
        bot.repairs = [(at, amount) for at, amount in bot.repairs if at > now]
        if ready:
            self.heal_practice_bot(bot, sum(ready), now)
        if self.map_rule == "encounter":
            self.tick_encounter_bot(bot, now, elapsed)
            return
        if self.map_mode == BIOCHEMICAL_ENTRY:
            if bot.index in self.bio_forms:
                self.tick_biochemical_bot(bot, now, elapsed)
            else:
                self.tick_biochemical_federal(bot, now, elapsed)
            return
        blinded = 1010 in bot.effects
        if blinded != bot.blind_wandering:
            bot.blind_wandering = blinded
            bot.aim_target = bot.combat_target = bot.target_challenger = bot.turret_command = None
            bot.pursuit_target = bot.cover_plan = bot.flag_role = None
            bot.last_contact = None
            bot.flank_target = bot.retreat_target = None
            bot.support_ally = bot.support_anchor = bot.support_goal = None
            bot.flag_patrol = None
            bot.flag_patrol_retry_at = 0
            bot.target = bot.navigation_goal = bot.blocked_since = None
            bot.aim_ready_at = bot.target_switch_at = bot.pursuit_until = bot.escape_until = bot.replan_at = 0
            bot.path.clear()
        if blinded:
            self.stop_practice_bot_flame(bot, now)
            self.use_bot_items(bot, None, now)
            self.move_practice_bot(bot, None, now, elapsed, bot.yaw)
            self.restore_practice_bot_weapon(bot, now)
            return
        props = bot.loadout["prop"]
        units = list(self.practice_units())
        opponents = [(planar_distance(bot.position, position), index, position, yaw)
                     for index, camp, position, yaw in units if camp != bot.camp]
        detectable = [enemy for enemy in opponents if 2040 not in self.practice_effects(enemy[1])
                      and "stealth" not in self.practice_crew_effects.get(enemy[1], {})]
        flame_reach = props.get(40, 0) / 100 if bot.loadout["flame"] else 0
        spotters = tuple(self.practice_spotters(bot.camp))
        enemies = []
        for distance, index, position, yaw in detectable:
            direct = distance <= flame_reach or self.practice_geometry.clear_path(bot.position, position)
            if any(self.practice_can_spot(observer, sight, index, position, allow_line=direct)
                   for observer, sight in spotters):
                enemies.append((distance, index, position, yaw))
        defending = self.practice_flag_defense_camp() == bot.camp
        attackable = [enemy for enemy in enemies if self.can_attack_practice_enemy(bot, enemy, now)]
        flag_enemies = [enemy for enemy in attackable if self.inside_practice_flag(enemy[2])] if defending else []
        role = ("capture" if bot.camp == self.practice_flag_rush_camp and self.can_claim_practice_flag(bot.index)
                else "defend" if defending and not flag_enemies else None)
        if role != bot.flag_role:
            bot.flag_role = role
            bot.cover_plan = None
            bot.flag_patrol = None
            bot.flag_patrol_retry_at = 0
            bot.replan_at = bot.escape_until = 0
            bot.blocked_since = None
        outnumbered = (enemies[0] if len(opponents) == len(enemies) == 1
                       and sum(camp == bot.camp for _, camp, _, _ in units) >= 2 else None)
        ranged = self.duel_support_target(bot, units, enemies, attackable, now)
        pursuit = None if ranged else self.choose_practice_bot_pursuit(
            bot, enemies, attackable, defending, now, outnumbered)
        attack_target = ranged or next((target for target in attackable if pursuit and target[1] == pursuit[1]), None)
        if attack_target:
            bot.combat_target, bot.target_challenger = attack_target[1], None
        elif flag_enemies or attackable:
            attack_target = self.choose_practice_bot_target(bot, flag_enemies or attackable, now)
        aim_target = attack_target or self.choose_practice_bot_target(bot, enemies, now)
        if aim_target:
            # Share the observed position, never a live coordinate after losing sight.
            self.team_contacts[bot.index] = (aim_target[1], aim_target[2], now)
        search_goal = self.practice_last_contact_goal(bot, aim_target, now)
        support_goal = self.practice_support_waypoint(bot, units, now, defending or attack_target is not None)
        movement_target = pursuit or aim_target
        if support_goal and not attack_target:
            movement_target = None
            bot.cover_plan = None
        if not (enemies or pursuit or support_goal or search_goal or defending or bot.flag_role):
            search_goal = self.bot_supply_goal(bot, now)
        if bot.index in self.drop_runners.values() and search_goal is not self.practice_drop_site:
            bot.path.clear()
            bot.navigation_goal = None
            bot.replan_at = bot.escape_until = 0
        previous_yaw = bot.yaw
        self.use_bot_items(bot, aim_target, now)
        self.move_practice_bot(bot, movement_target, now, elapsed,
                               previous_yaw, forced_pursuit=pursuit is not None, search_goal=support_goal or search_goal,
                               ranged_support=ranged is not None)
        self.restore_practice_bot_weapon(bot, now)
        if attack_target:
            self.cast_practice_commander_skill(bot.index, now)
        if aim_target:
            self.aim_and_fire_practice_bot(bot, aim_target, now, elapsed, allow_fire=attack_target is not None)
        elif not support_goal and bot.last_contact and now - bot.last_contact_at <= BOT_CLOSE_AIM_MEMORY and (
                planar_distance(bot.position, bot.last_contact[1]) <= HEAVY_CLOSE_DISTANCE):
            target, position = bot.last_contact
            self.aim_and_fire_practice_bot(bot, (0, target, position, 0), now, elapsed, allow_fire=False)
        else:
            bot.aim_target = bot.aim_aligned_at = None
            self.stop_practice_bot_flame(bot, now)
            # While moving without contact, let the turret lead the next turn a little.
            heading = bot.yaw
            focus = support_goal or search_goal or (bot.path[0] if bot.path else None)
            if bot.support_ally is not None:
                contact = self.team_contacts.get(bot.support_ally)
                if contact and now - contact[2] < 3:
                    focus = contact[1]
            if focus is not None:
                delta = angle_delta(heading, angle_to(bot.position, focus))
                heading = (heading + max(-40, min(40, delta))) % 360
            self.turn_bot_turret(bot, heading, now, elapsed)

    def tick_encounter_bot(self, bot, now, elapsed):
        maximum = bot.loadout["prop"][0]
        if not bot.encounter_retreating and bot.hp * 5 < maximum:
            bot.encounter_retreating = True
            bot.aim_target = bot.aim_aligned_at = bot.combat_target = None
            bot.path.clear()
            bot.navigation_goal = bot.blocked_since = None
            bot.escape_until = bot.replan_at = 0
            self.stop_practice_bot_flame(bot, now)
        self.restore_practice_bot_weapon(bot, now)
        if bot.encounter_retreating:
            bot.blind_wandering = False
            if planar_distance(bot.position, bot.spawn) > ENCOUNTER_RETREAT_RANGE:
                bot.encounter_heal_at = None
                self.move_practice_bot(bot, None, now, elapsed, bot.yaw, search_goal=bot.spawn)
                self.turn_bot_turret(bot, bot.yaw, now, elapsed)
                return
            bot.velocity = 0
            bot.path.clear()
            if bot.encounter_heal_at is None:
                bot.encounter_heal_at = now + 3
            elif now >= bot.encounter_heal_at:
                seconds = int(now - bot.encounter_heal_at) + 1
                bot.encounter_heal_at += seconds
                self.heal_practice_bot(bot, max(1, round(maximum * seconds / 20)), now)
            if bot.hp < maximum:
                return
            bot.encounter_retreating = False
            bot.encounter_heal_at = None
            bot.navigation_goal = bot.blocked_since = None
            bot.escape_until = bot.replan_at = 0
            self.set_practice_bot_route(bot, bot.roam_lane)

        bot.blind_wandering = 1010 in bot.effects
        self.move_practice_bot(bot, None, now, elapsed, bot.yaw)
        target = None
        if now >= bot.next_fire and not any(effect in bot.effects for effect in (1010, SILENCE_SHELL_ITEM)):
            sight = self.practice_property(bot.index, 36, now) / 100
            if 6 in bot.effects:
                sight *= 0.75
            enemies = ((planar_distance(bot.position, position), index, position, yaw)
                       for index, camp, position, yaw in self.practice_units()
                       if camp != bot.camp and CAMO_NET_ITEM not in self.practice_effects(index)
                       and "stealth" not in self.practice_crew_effects.get(index, {})
                       and self.practice_can_spot(bot.position, sight, index, position))
            target = next((enemy for enemy in sorted(enemies)
                           if self.can_attack_practice_enemy(bot, enemy, now)), None)
        bot.combat_target = target[1] if target else None
        if target:
            self.aim_and_fire_practice_bot(bot, target, now, elapsed)
        else:
            bot.aim_target = bot.aim_aligned_at = None
            self.stop_practice_bot_flame(bot, now)
            self.turn_bot_turret(bot, bot.yaw, now, elapsed)

    def practice_last_contact_goal(self, bot, enemy, now):
        if bot.flag_role:
            bot.last_contact = None
        elif enemy:
            distance, index, position, _ = enemy
            bot.last_contact = (index, position)
            bot.last_contact_at = now
            speed = max(2.5, self.practice_property(bot.index, 18, now) / 3600)
            bot.search_until = now + 7 + min(18, 2 * distance / speed)
        elif bot.last_contact:
            index, position = bot.last_contact
            if (now < bot.search_until and self.practice_health(index)
                    and planar_distance(bot.position, position) > 2.5):
                return position
            bot.last_contact = None
        return None

    def record_practice_engagement(self, source, target, now):
        if self.practice_camp(source) != self.practice_camp(target) and self.practice_health(source):
            self.practice_engagements[source] = (target, now)
            self.practice_engagements[target] = (source, now)

            if self.map_rule == "three" and self.practice_health(target):
                pair = tuple(sorted((source, target)))
                positions = {i: pos for i, _, pos, _ in self.practice_units()}
                if planar_distance(positions[source], positions[target]) <= HEAVY_CLOSE_DISTANCE:
                    # A third shot must not replace the original close pair.
                    self.active_close_duels(positions, now)
                    if not any(set(pair).intersection(other) for other in self.close_duels if other != pair):
                        self.close_duels[pair] = now

    def active_close_duels(self, positions, now):
        for pair, at in tuple(self.close_duels.items()):
            a, b = pair
            if (now - at > 7 or a not in positions or b not in positions
                    or planar_distance(positions[a], positions[b]) > HEAVY_CLOSE_DISTANCE + 4):
                del self.close_duels[pair]
        return self.close_duels

    def duel_support_target(self, bot, units, enemies, attackable, now):
        if self.map_rule != "three" or not attackable:
            return None
        positions = {i: pos for i, _, pos, _ in units}
        known = {i for i, camp, _, _ in units if camp == bot.camp}
        known.update(e[1] for e in enemies)
        fighting = set()
        for pair in self.active_close_duels(positions, now):
            if bot.index in pair:
                return None
            if known.issuperset(pair):
                fighting.update(pair)
        if not fighting or any(e[0] <= HEAVY_CLOSE_DISTANCE and e[1] not in fighting for e in attackable):
            return None
        choices = [e for e in attackable if e[1] in fighting]
        return self.choose_practice_bot_target(bot, choices, now) if choices else None

    def duel_support_goal(self, bot, enemy, clearance):
        distance, _, position, _ = enemy
        reach = BOT_TARGET_MID_DISTANCE + 5
        if bot.loadout["flame"]:
            reach = min(reach, bot.loadout["prop"][40] / 100 * 0.8)
        gap = reach - distance
        if gap <= 2 or distance < 0.01:
            return bot.position
        x, y, z = bot.position
        away = math.atan2(x-position[0], z-position[2])
        for offset in (0, 35, -35, 65, -65):
            angle = away + math.radians(offset)
            step = min(5, gap)
            point = (x + math.sin(angle)*step, y, z + math.cos(angle)*step)
            if (2 <= point[0] <= self.map_width-2 and 2 <= point[2] <= self.map_width-2
                    and self.practice_geometry.clear_path(bot.position, point, clearance)
                    and self.practice_geometry.clear_path(point, position)):
                return point
        return bot.position

    def practice_support_waypoint(self, bot, units, now, busy):
        ally = None
        if not busy and not bot.flag_role:
            reports = []
            for index, camp, position, yaw in units:
                if index == bot.index or camp != bot.camp:
                    continue
                opponent, engagement_at = self.practice_engagements.get(index, (None, -math.inf))
                active = opponent is not None and now - engagement_at <= BOT_SUPPORT_WINDOW and self.practice_health(opponent)
                seen, contact, at = self.team_contacts.get(index, (None, None, -math.inf))
                recent = now - at < 3 and self.practice_health(seen)
                if index == 0 and not active and 1010 not in self.practice_player_effects:
                    # Player sightings need not wait for the first hit.
                    sight = next((r for p,r in self.practice_spotters(1) if p == position), 0)
                    for other, team, pos, _ in units:
                        if (team != camp
                                and 2040 not in self.practice_effects(other)
                                and "stealth" not in self.practice_crew_effects.get(other, {})
                                and self.practice_can_spot(position, sight, other, pos)):
                            self.team_contacts[0] = (other, pos, now)
                            contact, recent = pos, True
                            break
                if active or recent:
                    if recent:
                        yaw = angle_to(position, contact)
                    reports.append((planar_distance(bot.position, position), index, position, yaw))
            ally = min(reports, default=None)
        if ally is None:
            bot.support_ally = bot.support_anchor = bot.support_goal = None
            # The trailing bot closes the gap. The leader keeps its opening route.
            if (not busy and not bot.flag_role and not bot.last_contact and self.practice_battle_deadline
                    and self.practice_battle_deadline - now > self.practice_duration - 35):
                for index,camp,pos,yaw in units:
                    if index == bot.index or camp != bot.camp or planar_distance(bot.position,pos) < 38:
                        continue
                    if planar_distance(pos,bot.spawn) <= planar_distance(bot.position,bot.spawn)+8:
                        continue
                    if now >= bot.support_refresh or bot.navigation_goal is None:
                        bot.support_refresh = now + 1.0
                        bot.replan_at = bot.escape_until = 0
                        bot.roam_entry.clear()
                        return pos
                    return bot.navigation_goal
            return None
        _, index, anchor, yaw = ally
        if index == bot.support_ally and (now < bot.support_refresh or planar_distance(anchor, bot.support_anchor) < 4):
            return bot.support_goal
        clearance = max(0.8, self.practice_hull(bot.index)[1][0])
        preferred = 1 if bot.roam_lane == 0 else -1
        x, y, z = anchor
        options = []
        for offset in (55 * preferred, -55 * preferred, 95 * preferred, -95 * preferred):
            angle = math.radians(yaw + offset)
            point = (x + 10 * math.sin(angle), y, z + 10 * math.cos(angle))
            if (all(2 <= v <= self.map_width - 2 for v in (point[0], point[2]))
                    and self.practice_geometry.clear_path(point, anchor, clearance)):
                options.append(point)
        goal = min(options, default=anchor, key=lambda point: (
            not self.practice_geometry.clear_path(bot.position, point, clearance), planar_distance(bot.position, point)))
        if index != bot.support_ally:
            self.rec.write(event="practice_bot_support", bot=bot.index, ally=index, goal=goal)
            bot.roam_entry.clear()
            bot.roam_goal = None
        bot.support_refresh = now + .5
        bot.escape_until = bot.replan_at = 0
        bot.blocked_since = None
        bot.path.clear()
        bot.support_ally, bot.support_anchor, bot.support_goal = index, anchor, goal
        return goal

    def choose_practice_bot_pursuit(self, bot, enemies, attackable, defending, now, outnumbered=None):
        previous = bot.pursuit_target
        target = None
        if not bot.flag_role and not defending and outnumbered:
            target = outnumbered
            if not previous or previous[1] != target[1]:
                bot.pursuit_until = 0
        elif not bot.flag_role and not defending and bot.hp * 10 > self.practice_property(bot.index, 0, now) * 7:
            if previous and now < bot.pursuit_until and self.practice_pursuit_health(previous[1], now):
                target = next((enemy for enemy in enemies if enemy[1] == previous[1]), None)
            else:
                ready = {enemy[1] for enemy in attackable}
                candidates = []
                for enemy in enemies:
                    _, index, _, _ = enemy
                    hp = self.practice_pursuit_health(index, now)
                    if not hp:
                        continue
                    for teammate, death_at in self.practice_last_death.items():
                        unit = self.practice_bots.get(teammate)
                        if (teammate != index and (unit.camp if unit else 1) == self.practice_camp(index)
                                and 0 <= now - death_at <= BOT_PURSUIT_WINDOW
                                and bot.pursuit_deaths.get(teammate) != death_at):
                            candidates.append((index not in ready, hp, *enemy[:2], teammate, death_at, enemy))
                if candidates:
                    _, _, _, _, teammate, death_at, target = min(candidates)
                    bot.pursuit_until = now + BOT_PURSUIT_DURATION
                    bot.pursuit_deaths[teammate] = death_at
                    self.rec.write(event="practice_bot_pursuit", bot=bot.index, target=target[1],
                                   teammate=teammate, duration=BOT_PURSUIT_DURATION)
        if (target and target[1]) != (previous and previous[1]):
            bot.cover_plan = None
            bot.replan_at = 0
        bot.pursuit_target = target
        return target

    def practice_pursuit_health(self, index, now):
        hp = self.practice_health(index)
        return hp if 0 < hp * 10 < self.practice_property(index, 0, now) * 3 else 0

    def can_attack_practice_enemy(self, bot, enemy, now):
        _, index, position, target_yaw = enemy
        victim = self.practice_bots.get(index)
        if now < (victim.invincible_until if victim else self.practice_invincible_until):
            return False
        aim = self.practice_auto_aim_point(index, position, target_yaw)
        yaw = angle_to(bot.position, aim)
        if bot.loadout["flame"]:
            if planar_distance(bot.position, aim) <= self.flame_attack_reach(bot.loadout) and bot.rounds:
                if self.practice_bot_shot_ray(bot, index, aim, yaw, flame=True) is not None:
                    return True
            if not self.available_bot_ammo(bot, index, now):
                return False
        return self.practice_bot_shot_ray(bot, index, aim, yaw) is not None

    def choose_practice_bot_target(self, bot, candidates, now):
        if not candidates:
            bot.combat_target = bot.target_challenger = None
            return None
        ordered = sorted(candidates, key=lambda target: target[:2])
        nearest = ordered[0]
        if nearest[0] <= HEAVY_CLOSE_DISTANCE:
            ordered = [target for target in ordered if target[0] <= HEAVY_CLOSE_DISTANCE]
        if nearest[0] > HEAVY_CLOSE_DISTANCE and nearest[0] <= BOT_TARGET_MID_DISTANCE:
            prefer_nearest = ordered[-1][0] - nearest[0] >= BOT_TARGET_DISTANCE_GAP
        else:
            prefer_nearest = False
        if prefer_nearest:
            ordered = [t for t in ordered if t[0] - nearest[0] < BOT_TARGET_DISTANCE_GAP]
        def specialty(t):
            stats = self.practice_stats(t[1])
            return bool(stats["artillery"] or stats["flame"] or stats["magazine"])
        priority = [t for t in ordered if specialty(t)]
        pool = priority or ordered
        best = min(pool, key=lambda t: (self.practice_health(t[1]), *t[:2]))
        current = next((t for t in candidates if t[1] == bot.combat_target), None)
        if current in pool and current[0] <= HEAVY_CLOSE_DISTANCE:
            bot.target_challenger = None
            return current
        if current is None or best[1] == bot.combat_target:
            bot.combat_target, bot.target_challenger = best[1], None
            return best
        if bot.target_challenger != best[1]:
            bot.target_challenger = best[1]
            bot.target_switch_at = now + BOT_TARGET_SWITCH_DELAY
        if now < bot.target_switch_at:
            return current
        bot.combat_target, bot.target_challenger = best[1], None
        return best

    def move_practice_bot(self, bot, enemy, now, elapsed, previous_yaw, forced_pursuit=False, search_goal=None, ranged_support=False):
        if 3 in bot.effects:
            # Immobilisation cannot finish a return-to-cover order.
            bot.velocity = bot.escape_until = bot.replan_at = 0
            bot.cover_plan = bot.blocked_since = bot.navigation_goal = None
            bot.path.clear()
            return
        distance, target, aim, target_yaw = enemy or (math.inf, None, None, 0)
        hull_type = bot.loadout["type"]
        half = self.practice_geometry.hulls[str(bot.loadout["shape"])][1]
        clearance = max(0.8, half[0])
        holding_flag = bot.flag_role == "capture" and self.inside_practice_flag(bot.position)
        flag_goal = None
        if holding_flag:
            flag_goal = self.practice_flag_patrol_goal(bot, clearance, now)
        else:
            bot.flag_patrol = None
        simple_combat = self.map_rule in ("encounter", "biochemical")
        if simple_combat:
            flank_goal = retreat_goal = None
        elif ranged_support:
            bot.flank_target = bot.retreat_target = None
            flank_goal, retreat_goal = None, self.duel_support_goal(bot, enemy, clearance)
        else:
            flank_goal, retreat_goal = (None, None) if bot.flag_role or not enemy else self.practice_close_maneuver(
                bot, enemy, clearance)
        if not enemy or bot.flag_role:
            bot.retreat_target = None
        close_pursuit = bool(not simple_combat and not bot.flag_role and enemy and flank_goal is None and retreat_goal is None
                             and (forced_pursuit or hull_type == 0
                                  or hull_type == 2 and distance <= HEAVY_CLOSE_DISTANCE))
        reloading_in_cover = bool(bot.cover_plan and bot.cover_plan.returning and now < bot.next_fire)
        if not (enemy or reloading_in_cover):
            bot.cover_plan = None
        if retreat_goal is not None:
            bot.cover_plan = None
        cover_goal = (self.heavy_combat_goal(bot, enemy, close_pursuit, clearance, now)
                      if not simple_combat and hull_type == 2 and (enemy or reloading_in_cover)
                      and retreat_goal is None and not bot.flag_role and not bot.blind_wandering else None)
        roaming = not (bot.flag_role or bot.blind_wandering or enemy or search_goal or cover_goal)
        if roaming:
            roam_goal = self.practice_roam_waypoint(bot, clearance, now)
        else:
            roam_goal = None
            if bot.flag_role or enemy:
                if bot.roam_goal is not None:
                    bot.roam_goal = None
                    bot.replan_at = 0
                bot.roam_entry.clear()
        if flank_goal is not None or retreat_goal is not None:
            aim = flank_goal if flank_goal is not None else retreat_goal
        elif close_pursuit:
            target_center, axes = hull_footprint(aim, target_yaw, self.practice_hull(target))
            side, target_half_width = axes[0]
            own_center, own_axes = hull_footprint(bot.position, bot.yaw, self.practice_hull(bot.index))
            own_width = sum(abs(axis[0] * side[0] + axis[1] * side[1]) * extent for axis, extent in own_axes)
            flank_radius = target_half_width + own_width + 0.12
            center_x = own_center[0] - bot.position[0]
            center_z = own_center[1] - bot.position[2]
            flank_points = [(target_center[0] + sign * side[0] * flank_radius - center_x, aim[1],
                             target_center[1] + sign * side[1] * flank_radius - center_z)
                            for sign in (1, -1)]
            escort = any(other.index != bot.index and other.camp == bot.camp and other.hp
                         and other.combat_target == target for other in self.practice_bots.values())
            if escort:
                if bot.roam_lane == 1:
                    flank_points.reverse()
            else:
                flank_points.sort(key=lambda point: planar_distance(bot.position, point))
            aim = next((point for point in flank_points if self.practice_geometry.clear_path(point, point, clearance)),
                       aim)
        elif enemy and not simple_combat and hull_type == 1 and not bot.flag_role:
            angle = math.radians(target_yaw + (90 if bot.roam_lane == 0 else -90))
            aim = (aim[0] + math.sin(angle) * MEDIUM_FLANK_DISTANCE, aim[1],
                   aim[2] + math.cos(angle) * MEDIUM_FLANK_DISTANCE)
        if cover_goal:
            aim = cover_goal
        direct_pursuit = ((close_pursuit or cover_goal is not None or flank_goal is not None or retreat_goal is not None)
                          and now >= bot.escape_until and self.practice_geometry.clear_path(bot.position, aim, clearance))
        if holding_flag:
            bot.target, bot.navigation_goal = target, flag_goal or bot.position
            bot.path = [flag_goal] if flag_goal is not None else []
        elif ranged_support and now >= bot.escape_until:
            bot.target, bot.navigation_goal = target, aim
            bot.path = [] if aim == bot.position else [aim]
        elif direct_pursuit:
            bot.target, bot.navigation_goal, bot.path = target, aim, [aim]
        elif now >= bot.escape_until and (target != bot.target or now >= bot.replan_at
                                          or ((roaming or search_goal) and (roam_goal or search_goal) != bot.navigation_goal)):
            bot.target, bot.replan_at = target, now + (0.75 if close_pursuit else 1.25)
            if bot.blind_wandering:
                goal = self.practice_blind_waypoint(bot, clearance)
                bot.replan_at = now + random.uniform(1.7, 2.4)
            elif bot.flag_role:
                goal = self.practice_flag_waypoint(bot, clearance, now)
            elif roaming:
                goal = roam_goal
            else:
                goal = cover_goal or search_goal or aim
            if not (roaming or search_goal) or goal != bot.navigation_goal or not bot.path:
                bot.navigation_goal = goal
                bot.path = ([goal] if self.practice_geometry.clear_path(bot.position, goal, clearance)
                            else self.practice_geometry.route(bot.position, goal, clearance))
        if not holding_flag and now >= bot.escape_until and bot.blocked_since is not None and now - bot.blocked_since >= 1.25:
            self.recover_practice_bot(bot, bot.navigation_goal, clearance, now)
        arrival_distance = 0.20 if direct_pursuit or flag_goal is not None else 0.65
        if bot.support_anchor is not None and search_goal == bot.support_anchor and len(bot.path) == 1:
            arrival_distance = 6.0
        while bot.path and planar_distance(bot.position, bot.path[0]) <= arrival_distance:
            bot.path.pop(0)
        if now >= bot.escape_until:
            for lookahead in range(min(3, len(bot.path) - 1), 0, -1):
                if self.practice_geometry.clear_path(bot.position, bot.path[lookahead], clearance):
                    del bot.path[:lookahead]
                    break
        speed = self.practice_property(bot.index, 18, now) / 3600
        max_speed = speed
        if 7 in bot.effects:
            speed *= 0.75
        if REFINED_FUEL_ITEM in bot.effects:
            speed *= 2
        if direct_pursuit:
            speed = min(speed, max(1.8, planar_distance(bot.position, aim) * 4))
        forward = True
        facing_enemy = angle_to(bot.position, enemy[2]) if enemy else bot.yaw
        heading = angle_to(bot.position, bot.path[0]) if bot.path else facing_enemy
        escaping = now < bot.escape_until and bool(bot.path)
        reverse_heading = (heading + 180) % 360
        if not enemy and search_goal and not bot.blind_wandering:
            facing_enemy = angle_to(bot.position, search_goal)
        if escaping:
            if abs(angle_delta(bot.yaw, heading)) > (85 if bot.velocity < 0 else 100):
                heading = reverse_heading
                forward = False
        elif not simple_combat and bot.path and (enemy or search_goal) and abs(angle_delta(facing_enemy, heading)) > (85 if bot.velocity < 0 else 95):
            heading = reverse_heading
            forward = False
        elif (bot.path and not enemy and (cover_goal or flag_goal is not None)
              and abs(angle_delta(bot.yaw, heading)) > (85 if bot.velocity < 0 else 100)
              and not search_goal):
            heading = reverse_heading
            forward = False
        turning = max(15, min(110, self.practice_property(bot.index, 19, now) / 10000
                              * (1.45 if hull_type == 0 else 1.25))) * elapsed
        delta = angle_delta(bot.yaw, heading)
        bot.yaw = (bot.yaw + max(-turning, min(turning, delta))) % 360
        if abs(delta) > 45 or not bot.path:
            speed = 0
        desired = speed if forward else -speed * 0.75
        acceleration = max(5.0, max_speed) * 2 * elapsed
        bot.velocity += max(-acceleration, min(acceleration, desired - bot.velocity))
        direction = math.radians(bot.yaw)
        stride = bot.velocity * elapsed
        if flag_goal is not None and bot.path:
            stride = math.copysign(min(abs(stride), planar_distance(bot.position, flag_goal)), stride)
        x, y, z = bot.position
        point = (x + math.sin(direction) * stride, y, z + math.cos(direction) * stride)
        moved = stride != 0 and all(2 <= coordinate <= self.map_width - 2 for coordinate in (point[0], point[2]))
        if holding_flag:
            moved = moved and self.inside_practice_flag(point)
        touching_target = blocked_elsewhere = False
        if moved:
            moved = self.practice_geometry.clear_path(bot.position, point, clearance)
            blocked_elsewhere = not moved
            current = hull_footprint(bot.position, previous_yaw, self.practice_hull(bot.index))
            candidate = hull_footprint(point, bot.yaw, self.practice_hull(bot.index))
            for index, _, position, yaw in self.practice_units(include_wrecks=self.map_mode != BIOCHEMICAL_ENTRY):
                if index == bot.index or planar_distance(point, position) > half[2] + self.practice_hull_length(index) + 2:
                    continue
                other = hull_footprint(position, yaw, self.practice_hull(index))
                current_gap, next_gap = footprint_gap(current, other), footprint_gap(candidate, other)
                if next_gap < min(0.08, current_gap):
                    if close_pursuit and index == target and current_gap <= 0.75:
                        touching_target = True
                    else:
                        blocked_elsewhere = True
                    moved = False
        if moved:
            bot.position = self.practice_geometry.point(point[0],point[2]) if self.map_sites else point
            bot.blocked_since = None
        elif stride:
            bot.velocity = 0
            if touching_target and not blocked_elsewhere:
                bot.blocked_since = None
            elif bot.blocked_since is None:
                bot.blocked_since = now
        elif (not bot.path and bot.navigation_goal
              and planar_distance(bot.position, bot.navigation_goal) > 1.4):
            if bot.blocked_since is None:
                bot.blocked_since = now
        if moved or previous_yaw != bot.yaw:
            root = int((bot.yaw + PRACTICE_SPAWN_ROOT_OFFSET) % 360)
            position = encode_arena_position(bot.position)
            self.send(frame(52, 120, pb_uint(1, bot.index) + pb_float(2, root * 1000 + int(bot.yaw))
                            + pb_bytes(3, position) + pb_bytes(4, position)), note="Practice bot movement")

    def practice_close_maneuver(self, bot, enemy, clearance):
        distance, index, target, target_yaw = enemy
        hull_type = bot.loadout["type"]
        target_type = self.practice_stats(index)["type"]
        if (hull_type == 2 and (distance <= HEAVY_CLOSE_DISTANCE
                                or (bot.retreat_target == index and distance < HEAVY_CLOSE_DISTANCE + 4))):
            bot.retreat_target = index
            away = angle_to(target, bot.position)
            x, y, z = bot.position
            for offset in (0, 30, -30, 60, -60):
                angle = math.radians(away + offset)
                point = (x + math.sin(angle) * 5, y, z + math.cos(angle) * 5)
                if (all(2 <= coordinate <= self.map_width - 2 for coordinate in (point[0], point[2]))
                        and self.practice_geometry.clear_path(bot.position, point, clearance)):
                    return None, point
            return None, bot.position
        bot.retreat_target = None
        if hull_type not in (0, 1) or target_type != 2 or distance > HEAVY_CLOSE_DISTANCE + 8:
            bot.flank_target = None
            return None, None
        center, ((side, width), (front, length)) = hull_footprint(target, target_yaw, self.practice_hull(index))
        own_center, own_axes = hull_footprint(bot.position, bot.yaw, self.practice_hull(bot.index))
        own_width = sum(abs(axis[0] * side[0] + axis[1] * side[1]) * extent for axis, extent in own_axes)
        lateral = width + own_width + 0.65
        offset_x, offset_z = own_center[0] - bot.position[0], own_center[1] - bot.position[2]
        sweep = max(2.8, min(5.5, length * 1.35))

        def flank_point(sign, end):
            return (center[0] + sign * side[0] * lateral + front[0] * sweep * end - offset_x,
                    bot.position[1],
                    center[1] + sign * side[1] * lateral + front[1] * sweep * end - offset_z)

        if bot.flank_target != index:
            bot.flank_target = index
            occupied_side = next((ally.flank_side for ally in self.practice_bots.values()
                                  if ally.index != bot.index and ally.camp == bot.camp and ally.hp
                                  and ally.flank_target == index), None)
            bot.flank_side, bot.flank_end = min(
                ((sign, end) for sign in (1, -1) for end in (1, -1)),
                key=lambda pair: (not self.practice_geometry.clear_path(bot.position, flank_point(*pair), clearance),
                                  pair[0] == occupied_side,
                                  planar_distance(bot.position, flank_point(*pair))))
        point = flank_point(bot.flank_side, bot.flank_end)
        other = flank_point(bot.flank_side, -bot.flank_end)
        if ((planar_distance(bot.position, point) <= 1.05
             or not self.practice_geometry.clear_path(point, point, clearance))
                and self.practice_geometry.clear_path(bot.position, other, clearance)):
            bot.flank_end = -bot.flank_end
            point = other
        return point, None

    def patrol_loop(self, bot, clearance, phase):
        key = bot.camp, round(clearance, 2), phase
        if key not in self.patrol_loops:
            x,z = self.flag_center or ((237,198) if self.arena[1] == 83 else (self.map_width/2,)*2)
            if phase == "advance":
                if len(self.camps) == 3:
                    enemy_base = self.map_sites[bot.camp % 3][0]
                else:
                    enemy_base = self.practice_target_position if bot.camp == 1 else self.practice_spawn
                x += .38 * (enemy_base[0]-x)
                z += .38 * (enemy_base[2]-z)
            loop = []
            for heading in range(0,360,45):
                angle = math.radians(heading)
                for radius in (30,24,36,20,42):
                    u,v = round(x+radius*math.cos(angle)), round(z+radius*math.sin(angle))
                    point = self.practice_geometry.point(u,v) if self.map_sites else (u,bot.spawn[1],v)
                    if self.practice_geometry.clear_path(point,point,max(2.5,clearance)):
                        loop.append(point)
                        break
            self.patrol_loops[key] = tuple(loop)
        loop = self.patrol_loops[key]
        return loop if bot.roam_lane else loop[::-1]

    def practice_roam_waypoint(self, bot, clearance, now):
        lead = False
        phase = "encounter"
        if self.map_rule != "encounter":
            scores = self.team_kills()
            lead = scores[bot.camp-1] > max(score for c,score in enumerate(scores,1) if c != bot.camp)
            phase = "advance" if lead else "center"
        if bot.patrol_phase != phase:
            if bot.patrol_phase or lead:
                bot.roam_entry.clear()
            else:
                # Keep the randomized approach, then converge before the teams split too far.
                del bot.roam_entry[1:]
            loop = bot.roam_patrol if phase == "encounter" else self.patrol_loop(bot,clearance,phase)
            if len(loop) >= 3:
                bot.roam_patrol = loop
            bot.patrol_phase = phase
            bot.roam_goal = None
            bot.replan_at = 0
        goal = bot.roam_goal
        if goal and planar_distance(bot.position, goal) > 2 and now < bot.roam_goal_until:
            return goal
        if bot.roam_entry:
            point = bot.roam_entry.pop(0)
        elif goal in bot.roam_patrol:
            point = bot.roam_patrol[(bot.roam_patrol.index(goal) + 1) % len(bot.roam_patrol)]
        else:
            point = min(bot.roam_patrol, default=bot.position, key=lambda p: (
                not self.practice_geometry.clear_path(bot.position, p, clearance), planar_distance(bot.position, p)))
        bot.roam_goal = point
        distance = planar_distance(bot.position, point)
        speed = max(2.5, self.practice_property(bot.index, 18, now) / 3600)
        bot.roam_goal_until = now + 10 + 2 * distance / speed
        bot.blocked_since = None
        bot.escape_until = 0
        return point

    def practice_blind_waypoint(self, bot, clearance):
        x, y, z = bot.position
        heading = random.uniform(-55, 55)
        turn = random.choice((-1, 1))
        for radius in (random.uniform(6, 9), 3.5):
            for offset in (0, 45, -45, 90, -90, 135, -135, 180):
                angle = math.radians(bot.yaw + heading + turn * offset)
                point = (x + radius * math.sin(angle), y, z + radius * math.cos(angle))
                if (all(2 <= coordinate <= self.map_width - 2 for coordinate in (point[0], point[2]))
                        and self.practice_geometry.clear_path(bot.position, point, clearance)):
                    return point
        return bot.position

    def heavy_combat_goal(self, bot, enemy, close, clearance, now):
        if close:
            bot.cover_plan = None
            return None
        plan = bot.cover_plan
        if enemy:
            _, target, threat, _ = enemy
            if plan is None or plan.target != target:
                plan = bot.cover_plan = HeavyCoverPlan(target, threat, now)
            plan.threat, plan.last_seen = threat, now
        elif plan is None or now > max(plan.last_seen + 8, min(bot.next_fire + 5, plan.last_seen + 15)) or not any(
                index == plan.target for index, _, _, _ in self.practice_units()):
            bot.cover_plan = None
            return None
        geometry = self.practice_geometry
        if plan.shelter and now >= plan.next_scan and geometry.clear_path(plan.threat, plan.shelter):
            plan.shelter = plan.peek = None
            plan.returning = False
        if plan.shelter:
            if plan.returning:
                if planar_distance(bot.position, plan.shelter) > 0.65 or now < bot.next_fire:
                    return plan.shelter
                plan.returning = False
            if not enemy and planar_distance(bot.position, plan.peek) <= 0.25 and now >= plan.next_scan:
                plan.shelter = plan.peek = None
            else:
                return plan.peek
        if enemy and now >= plan.next_scan:
            plan.next_scan = now + 1.1
            plan.shelter, plan.peek = self.find_heavy_cover(bot, plan.threat, clearance)
            if plan.shelter:
                plan.returning = now < bot.next_fire
                self.rec.write(event="practice_heavy_cover", index=bot.index, target=plan.target,
                               shelter=plan.shelter, peek=plan.peek)
                return plan.shelter if plan.returning else plan.peek
        if not enemy:
            return None
        return self.heavy_advance_point(bot, plan.threat, clearance, now)

    def find_heavy_cover(self, bot, threat, clearance):
        geometry = self.practice_geometry
        x, y, z = bot.position
        bearing = angle_to(bot.position, threat)
        preferred = 1 if bot.index % 2 else -1
        for distance in (5, 8, 12, 16):
            for offset in (90, -90, 120, -120, 65, -65, 150, -150, 180):
                angle = math.radians(bearing + offset * preferred)
                dx, dz = math.sin(angle) * distance, math.cos(angle) * distance
                shelter = (x + dx, y, z + dz)
                if (not all(2 <= v <= self.map_width - 2 for v in (shelter[0], shelter[2]))
                        or not geometry.clear_path(bot.position, shelter, clearance)
                        or geometry.clear_path(threat, shelter)):
                    continue
                # Look for a firing point on the same reversibly traversable approach.
                for ratio in (0.55, 0.33, 0.1, 0):
                    peek = (x + dx * ratio, y, z + dz * ratio)
                    if geometry.clear_path(threat, peek):
                        return shelter, peek
        return None, None

    def heavy_advance_point(self, bot, threat, clearance, now):
        x, y, z = bot.position
        bearing = angle_to(bot.position, threat)
        distance = planar_distance(bot.position, threat)
        side = 1 if (int(now / 4) + bot.index) % 2 else -1
        offsets = (35, 75, -75, 120, -120) if distance > 34 else (80, 110, -80, -110, 35)
        for offset in offsets:
            angle = math.radians(bearing + side * offset)
            point = (x + 6 * math.sin(angle), y, z + 6 * math.cos(angle))
            if (all(2 <= v <= self.map_width - 2 for v in (point[0], point[2]))
                    and self.practice_geometry.clear_path(bot.position, point, clearance)):
                return point
        return threat

    def recover_practice_bot(self, bot, goal, clearance, now):
        geometry = self.practice_geometry
        length = self.practice_hull_length(bot.index)
        blockers = [(position, length + self.practice_hull_length(index) + 0.5)
                    for index, _, position, _ in self.practice_units(include_wrecks=self.map_mode != BIOCHEMICAL_ENTRY)
                    if index != bot.index and planar_distance(bot.position, position) < 15]
        route = geometry.route(bot.position, goal, clearance, blockers) if goal else []
        if route and planar_distance(bot.position, route[-1]) > 2:
            bot.path = route
        else:
            x, y, z = bot.position
            for offset in (180, 120, -120, 90, -90, 45, -45, 0):
                angle = math.radians(bot.yaw + offset)
                point = (x + 4 * math.sin(angle), y, z + 4 * math.cos(angle))
                if (all(2 <= coordinate <= self.map_width - 2 for coordinate in (point[0], point[2]))
                        and geometry.clear_path(bot.position, point, clearance)
                        and all(planar_distance(point, position) >= min(radius, planar_distance(bot.position, position))
                                for position, radius in blockers)):
                    bot.path = [point]
                    break
        bot.blocked_since = now
        bot.escape_until = now + 2.5
        self.rec.write(event="practice_bot_repath", index=bot.index, position=bot.position,
                       next_point=bot.path[0] if bot.path else None)

    def practice_auto_aim_point(self, index, position, yaw):
        hull = self.practice_hull(index)
        (x, z), _ = hull_footprint(position, yaw, hull)
        height = hull[0][1] if hull else 1.0
        return x, position[1] + height, z

    def turn_bot_turret(self, bot, desired_yaw, now, elapsed, force=False):
        if bot.effects.get(TURRET_LOCK_SHELL_ITEM, 0) > now:
            return
        turn = min(48, max(20, bot.loadout["prop"][20] / 10000 * 1.4)) * elapsed
        delta = angle_delta(bot.turret, desired_yaw)
        bot.turret = (bot.turret + max(-turn, min(turn, delta))) % 360
        if (force or bot.turret_command is None or now >= bot.turret_refresh
                or abs(angle_delta(bot.turret_command, desired_yaw)) >= 1):
            bot.turret_command = desired_yaw
            bot.turret_refresh = now + .5
            self.send(frame(52, 130, pb_uint(1, bot.index) + pb_uint(2, 0) + pb_float(3, desired_yaw)),
                      note="Practice bot turret")

    def aim_and_fire_practice_bot(self, bot, enemy, now, elapsed, allow_fire=True):
        _, target, position, target_yaw = enemy
        if 1010 in bot.effects:
            bot.aim_aligned_at = None
            self.stop_practice_bot_flame(bot, now)
            return
        props = bot.loadout["prop"]
        aim = self.practice_auto_aim_point(target, position, target_yaw)
        desired_yaw = angle_to(bot.position, aim)
        changed_target = bot.aim_target != target
        if changed_target:
            bot.aim_target = target
            bot.aim_aligned_at = None
            delay = min(0.38, max(0.12, bot.loadout["aim_seconds"] * 0.30))
            if "crew_aim" in self.practice_crew_effects.get(bot.index, {}):
                delay = 0
            elif self.practice_crew_modifier(bot.index, "accuracy", now):
                delay *= 0.8
            bot.aim_ready_at = now + delay / (0.75 if self.practice_gunner_injured(bot.index, now) else 1)
        self.turn_bot_turret(bot, desired_yaw, now, elapsed, changed_target)
        if bot.effects.get(SILENCE_SHELL_ITEM, 0) > now:
            bot.aim_aligned_at = None
            self.stop_practice_bot_flame(bot, now)
            return
        if abs(angle_delta(bot.turret, desired_yaw)) > 3:
            bot.aim_aligned_at = None
            self.stop_practice_bot_flame(bot, now)
            return
        if bot.aim_aligned_at is None:
            bot.aim_aligned_at = now
        victim = self.practice_bots.get(target)
        if not allow_fire or now < (victim.invincible_until if victim else self.practice_invincible_until):
            self.stop_practice_bot_flame(bot, now)
            return
        magazine, flame = bot.loadout["magazine"], bot.loadout["flame"]
        flame_reach = self.flame_attack_reach(bot.loadout) if flame else 0
        flame_in_range = bool(flame and planar_distance(bot.position, aim) <= flame_reach)
        if flame and (not flame_in_range or not bot.rounds or changed_target):
            self.stop_practice_bot_flame(bot, now)
        if now < max(bot.aim_ready_at, bot.aim_aligned_at + BOT_FIRE_ALIGNMENT_SECONDS):
            self.stop_practice_bot_flame(bot, now)
            return
        ammo = self.available_bot_ammo(bot, target, now)
        trajectory = (self.practice_bot_shot_ray(bot, target, aim, bot.turret)
                      if ammo or not flame else None)
        if trajectory is None and flame_in_range and bot.rounds:
            ammo = 0
            trajectory = self.practice_bot_shot_ray(bot, target, aim, bot.turret, flame=True)
        if trajectory is None:
            self.stop_practice_bot_flame(bot, now)
            return
        origin, impact, ray = trajectory
        if now < bot.next_fire:
            return
        if bot.cover_plan and bot.cover_plan.returning and 3 not in bot.effects:
            self.stop_practice_bot_flame(bot, now)
            return
        if ammo and not self.spend_bot_item(bot, ammo, now):
            return
        if flame and not ammo and not flame_in_range:
            return
        if not ammo and (magazine or flame):
            if not bot.rounds:
                return
            bot.rounds -= 1
            if flame or bot.rounds == 0:
                bot.reload_at = now + (flame[1] if flame else self.practice_property(bot.index, 38, now)) / 1000
            if flame:
                self.rec.write(event="practice_bot_flame_energy", index=bot.index, remaining=bot.rounds,
                               capacity=flame[0], reason="spent")
        bot.next_fire = now + max(self.practice_property(bot.index, 2, now) / 1000, 0.1)
        self.record_practice_engagement(bot.index, target, now)
        if bot.cover_plan and bot.cover_plan.shelter:
            bot.cover_plan.returning = True
        self.break_practice_stealth_locked(bot.index, now)
        artillery = bot.loadout["artillery"]
        attack_type = 3 if artillery else 2 if flame and not ammo else 1 if magazine else 0
        flaming = attack_type == FLAMETHROWER_FIRE_TYPE
        if not flaming:
            self.stop_practice_bot_flame(bot, now)
        if not bot.flame_firing:
            packet = (pb_uint(1, bot.index) + pb_uint(2, 0xffffffff) + pb_bytes(3, encode_arena_position(impact))
                      + pb_float(4, bot.turret) + pb_uint(5, ammo) + pb_uint(6, attack_type)
                      + pb_bytes(7, pb_uint(1, 0xffffffff)))
            self.send(frame(52, 131, packet), note="Practice bot fires")
        if flaming:
            bot.flame_firing = True
            bot.flame_stop_retry_at = 0.0
        if not artillery and not flaming:
            # The firing ray already confirmed this target as the first collision.
            # Only the remote animation travels. Never enqueue a second hit.
            plate = self.practice_direct_plate(target, impact)
            self.resolve_practice_shell(bot.index, target, plate, ammo, now)
            return
        speed = 75 if artillery else 220
        length = math.sqrt(sum(value * value for value in ray))
        if length > 0.01:
            velocity = tuple(value * speed / length for value in ray)
            reach = min(flame_reach, length + 4) if flame and not ammo else length + 5
            self.practice_projectiles.append((bot.index, origin, velocity, reach, ammo))

    def restore_practice_bot_weapon(self, bot, now):
        if not bot.reload_at or now < bot.reload_at:
            return
        flame = bot.loadout["flame"]
        if not flame:
            bot.rounds = bot.loadout["magazine"][0]
            bot.reload_at = 0
            return
        capacity, recharge_ms = flame
        interval = recharge_ms / 1000
        restored = 1 + int((now - bot.reload_at) / interval)
        bot.rounds = min(capacity, bot.rounds + restored)
        bot.reload_at = 0 if bot.rounds == capacity else bot.reload_at + restored * interval
        self.rec.write(event="practice_bot_flame_energy", index=bot.index, remaining=bot.rounds,
                       capacity=capacity, reason="restored")

    def send_practice_bot_flame_stop(self, bot):
        self.send(frame(52, 132, pb_uint(1, FLAMETHROWER_FIRE_TYPE) + pb_uint(2, bot.index)),
                  note="Practice bot stops flame")

    def stop_practice_bot_flame(self, bot, now):
        if bot.flame_firing:
            bot.flame_firing = False
            # A remote start can still be queued while Unity finishes rotating the turret.
            bot.flame_stop_retry_at = now + 0.45
            self.send_practice_bot_flame_stop(bot)

    def practice_first_collision(self, source, start, delta, *, flame=False):
        wall = None if flame else self.practice_geometry.world_hit(start, delta)
        closest = (wall, None, None) if wall is not None else None
        include_wrecks = not flame and self.map_mode != BIOCHEMICAL_ENTRY
        for index, _, position, yaw in self.practice_units(include_wrecks=include_wrecks):
            if index == source:
                continue
            hull = self.practice_geometry.hulls.get(str(self.practice_stats(index)["shape"]))
            hit = vehicle_fraction(start, delta, position, yaw, hull)
            if hit is not None and (closest is None or hit[0] < closest[0]):
                closest = (hit[0], index, hit[1]) if self.practice_health(index) else (hit[0], None, None)
        return closest

    def practice_bot_shot_ray(self, bot, target, aim, yaw, *, flame=False):
        angle = math.radians(yaw)
        mount = (bot.position[0], bot.position[1] + 1.6, bot.position[2])
        offset = min(2.45, planar_distance(bot.position, aim) * 0.5)
        barrel = (math.sin(angle) * offset, 0, math.cos(angle) * offset)
        if self.practice_first_collision(bot.index, mount, barrel, flame=flame) is not None:
            return None
        origin = tuple(a + b for a, b in zip(mount, barrel))
        toward = subtract(aim, origin)
        distance = math.hypot(toward[0], toward[2])
        if distance <= 0.01:
            return None
        ray = (math.sin(angle) * distance, toward[1], math.cos(angle) * distance)
        hit = self.practice_first_collision(bot.index, origin, ray, flame=flame)
        if hit is not None and hit[1] == target:
            impact = tuple(a + b * hit[0] for a, b in zip(origin, ray))
            return origin, impact, ray
        return None

    def practice_direct_plate(self, target, impact):
        # Mirror SimpleBullet.HitTankPart using the map's half-extents.
        victim = self.practice_bots.get(target)
        position = victim.position if victim else self.practice_player_position
        yaw = victim.yaw if victim else self.practice_player_yaw
        center, half = self.practice_hull(target) or ((0, 1, 0), (1.55, 1, 2.4))
        point = (position[0] - center[0], position[1], position[2] - center[2])
        angle = abs(angle_delta(yaw, angle_to(point, impact)))
        limit = math.atan2(half[2], 3 * half[0]) * 180 / 3.14
        return 0 if angle <= limit else 2 if angle >= 180 - limit else 1

    def practice_hull_length(self, index):
        hull = self.practice_hull(index)
        return hull[1][2] if hull else 2.4

    def practice_hull(self, index):
        return self.practice_geometry.hulls.get(str(self.practice_stats(index)["shape"]))

    def tick_practice_projectiles(self, now, elapsed):
        remaining = []
        for source, start, velocity, range_left, ammo in self.practice_projectiles:
            speed = math.sqrt(sum(component * component for component in velocity))
            distance = min(range_left, speed * elapsed)
            delta = tuple(component * distance / speed for component in velocity)
            flame = not ammo and self.practice_stats(source)["flame"] is not None
            hit = self.practice_first_collision(source, start, delta, flame=flame)
            if hit is not None:
                fraction, target, plate = hit
                if self.practice_stats(source)["artillery"]:
                    impact = tuple(a + b * max(0, fraction - 0.01) for a, b in zip(start, delta))
                    self.resolve_practice_blast(source, impact, ammo, now)
                elif target is not None and self.practice_camp(source) != self.practice_camp(target):
                    self.resolve_practice_shell(source, target, plate, ammo, now, flame=flame)
                continue
            if distance < range_left:
                remaining.append((source, tuple(a + b for a, b in zip(start, delta)), velocity,
                                  range_left - distance, ammo))
            elif self.practice_stats(source)["artillery"]:
                self.resolve_practice_blast(source, tuple(a + b for a, b in zip(start, delta)), ammo, now)
        self.practice_projectiles = remaining

    def resolve_practice_blast(self, source, impact, ammo, now):
        radius, camp = self.practice_stats(source)["artillery"], self.practice_camp(source)
        targets = []
        for index, team, position, yaw in list(self.practice_units()):
            height = (position[0], position[1] + 1.2, position[2])
            if (team != camp and planar_distance(impact, height) <= radius
                    and self.practice_geometry.world_hit(impact, subtract(height, impact)) is None):
                targets.append(index)
                direction = abs(angle_delta(yaw, angle_to(position, impact)))
                plate = 0 if direction <= 45 else 2 if direction >= 135 else 1
                self.resolve_practice_shell(source, index, plate, ammo, now)
        if source == 0 and targets:
            self.practice_hits += 1
        self.rec.write(event="practice_artillery_blast", source=source, ammo=ammo, impact=impact,
                       radius=radius, targets=targets)

    def available_bot_ammo(self, bot, target, now):
        effects = self.practice_effects(target)
        choices = (1040, 1101, 1020, 1010, 1030) if self.practice_stats(target)["type"] == 2 else (1020, 1010, 1030)
        for item in choices:
            if item not in effects and (item != 1101 or not any(index == target for _, index, _, _ in self.practice_burns)):
                if self.can_spend_bot_item(bot, item, now):
                    return item
        return 0

    def can_spend_bot_item(self, bot, item, now):
        return (bot.inventory.get(item, 0) > 0
                and now >= max(bot.next_item, bot.item_cooldowns.get(item, 0))
                and (item not in BOT_ATTACK_ITEMS or now >= bot.next_attack_item))

    def spend_bot_item(self, bot, item, now):
        if not self.can_spend_bot_item(bot, item, now):
            return False
        bot.inventory[item] -= 1
        bot.next_item = now + BOT_ITEM_PUBLIC_COOLDOWN
        bot.item_cooldowns[item] = now + BOT_ITEM_COOLDOWNS[item]
        if item in BOT_ATTACK_ITEMS:
            bot.next_attack_item = now + BOT_ATTACK_ITEM_COOLDOWN
        self.rec.write(event="practice_bot_item", index=bot.index, item=item, remaining=bot.inventory[item],
                       cooldown_seconds=BOT_ITEM_COOLDOWNS[item], shared_seconds=BOT_ITEM_PUBLIC_COOLDOWN,
                       attack_shared_seconds=BOT_ATTACK_ITEM_COOLDOWN if item in BOT_ATTACK_ITEMS else 0)
        return True

    def cleanse_practice_unit(self, target, now):
        effects = self.practice_effects(target)
        for key in (*PRACTICE_INJURY_BUFFS, SLOW_SHELL_ITEM, 1010, 1020, 1030, 1040, 1041, 1042, 1100):
            effects.pop(key, None)
        self.practice_burns = [burn for burn in self.practice_burns if burn[1] != target]
        self.extinguish_practice_engine_fire(target)
        for buff in (*PRACTICE_INJURY_BUFFS.values(), 11, 12, 13, 14, 15, 40):
            if target:
                self.clear_bot_visual(self.practice_bots[target], buff)
            else:
                self.clear_practice_hero_buff(buff)
        if not target:
            self.practice_player_damage.clear()
            self.send_practice_player_damage(now)
        self.practice_set_effect(target, 42, target, 1, now)

    def use_bot_items(self, bot, enemy, now):
        maximum = self.practice_property(bot.index, 0, now)
        if ((any(effect in bot.effects for effect in (2, 8, 1020))
             or any(index == bot.index for _, index, _, _ in self.practice_engine_fires))
                and self.spend_bot_item(bot, 2090, now)):
            self.cleanse_practice_unit(bot.index, now)
        elif bot.hp * 2 < maximum and self.spend_bot_item(bot, 2050, now):
            amount = maximum * 15 // 100
            self.heal_practice_bot(bot, amount, now)
            bot.repairs.extend((now + tick, amount * tick // 5 - amount * (tick - 1) // 5) for tick in range(1, 6))
        elif enemy and enemy[0] <= 5 and self.spend_bot_item(bot, 3000, now):
            self.place_practice_mine(bot.index, bot.position, now)
        elif enemy and 12 <= enemy[0] <= 35 and bot.loadout["type"] == 0:
            for item, duration, buff in ((2040, 10, 10),
                                         (REFINED_FUEL_ITEM, REFINED_FUEL_SECONDS, REFINED_FUEL_BUFF)):
                if item not in bot.effects and self.spend_bot_item(bot, item, now):
                    bot.effects[item] = now + duration
                    self.practice_set_effect(bot.index, buff, bot.index, duration, now)
                    if item == 2040:
                        self.send_bot_camouflage(bot, True)
                    break

    def place_practice_mine(self, source, position, now):
        self.practice_mine_serial += 1
        index = self.practice_mine_serial
        self.practice_mines.append((index, source, position, now + 0.5, now + 60))
        x, _, z = position
        self.send(frame(52, 113, pb_uint(1, index) + pb_uint(2, self.practice_camp(source)) +
                        pb_bytes(3, "地雷") + pb_bytes(4, encode_arena_position((x, 0.73, z))) +
                        pb_uint(5, 1) + pb_uint(6, 1) + pb_uint(7, 0)), note="Practice mine armed")

    def tick_practice_mines(self, now):
        remaining = []
        for mine, source, position, armed_at, expires in self.practice_mines:
            if now >= expires:
                self.send(frame(52, 112, pb_uint(1, mine)), note="Practice mine expired")
                continue
            targets = [index for index, camp, other, _ in self.practice_units()
                       if camp != self.practice_camp(source) and planar_distance(position, other) <= 5
                       and self.practice_geometry.clear_path(position, other)]
            if now < armed_at or not targets:
                remaining.append((mine, source, position, armed_at, expires))
                continue
            self.send(frame(52, 150, pb_uint(1, targets[0]) + pb_uint(2, mine)), note="Practice mine triggered")
            self.send(frame(52, 112, pb_uint(1, mine)), note="Practice mine removed")
            for index in targets:
                self.apply_practice_damage(source, index, self.practice_stats(index)["prop"][0] // 2, now)
        self.practice_mines = remaining

    def practice_camp(self, index):
        return self.practice_bots[index].camp if index else self.player_camp

    def heal_practice_bot(self, bot, amount, now):
        hp = min(self.practice_property(bot.index, 0, now), bot.hp + amount)
        self.practice_set_health(bot.index, hp)

    def clear_bot_visual(self, bot, buff):
        previous = bot.visuals.pop(buff, None)
        if previous is not None:
            self.send(frame(55, 7, pb_uint(1, bot.index) + pb_uint(2, previous[0])), note="Practice bot buff expired")

    def send_bot_camouflage(self, bot, hidden):
        self.send_practice_camouflage(bot.index, hidden)

    def practice_spotters(self, camp):
        for index, team, position, _ in self.practice_units(include_wrecks=self.map_mode != BIOCHEMICAL_ENTRY):
            if team != camp:
                continue
            sight = self.practice_stats(index)["prop"][36] / 100
            if self.practice_health(index):
                if 1010 in self.practice_effects(index):
                    continue
                injury = self.practice_effects(index) if index else self.practice_player_damage
                if 6 in injury:
                    sight *= 0.75
            yield position, sight

    def update_practice_visibility(self, now=None):
        now = time.monotonic() if now is None else now
        observers = tuple(self.practice_spotters(self.player_camp))
        for bot in self.practice_bots.values():
            if bot.camp != self.player_camp:
                spotted = any(self.practice_can_spot(position, sight, bot.index, bot.position)
                              for position, sight in observers)
                if spotted:
                    self.practice_last_spotted[bot.index] = now
                elif observers:
                    spotted = now - self.practice_last_spotted.get(bot.index, -math.inf) < PRACTICE_SIGHT_LOSS_DELAY
                self.send_practice_camouflage(bot.index, False, unspotted=not spotted)

    def practice_can_spot(self, position, sight, index, observed, *, allow_line=True):
        if sight <= 0:
            return False
        distance = planar_distance(position, observed)
        if distance <= PRACTICE_PROXIMITY_SPOTTING:
            return True
        return allow_line and distance <= sight and self.practice_has_spotting_line(position, index, observed)

    def practice_has_spotting_line(self, position, index, observed):
        geometry = self.practice_geometry
        if geometry.clear_path(position, observed):
            return True
        center, half = self.practice_hull(index)
        upper = center[1] + half[1] - 0.12
        if upper <= 1.5:
            return False
        eye = (position[0], position[1] + 1.5, position[2])
        target = (observed[0], observed[1] + upper, observed[2])
        return geometry.world_hit(eye, subtract(target, eye)) is None

    def send_practice_camouflage(self, index, hidden, *, unspotted=None):
        hidden = hidden or "stealth" in self.practice_crew_effects.get(index, {}) or 2040 in self.practice_effects(index)
        if self.practice_camp(index) != 1:
            past = self.practice_view_hidden.get(index)
            if unspotted is None:
                unspotted = past[0] if past is not None else True
            hidden = hidden or unspotted
            if past is not None and past[1] == hidden:
                self.practice_view_hidden[index] = (unspotted, hidden)
                return
            self.practice_view_hidden[index] = (unspotted, hidden)
        flags = pb_bytes(3, pb_uint(1, 4) + pb_uint(2, int(hidden)))
        self.send(frame(53, 3, pb_uint(1, index) + flags), note="Practice camouflage")

    def revive_practice_bot(self, bot, now):
        if any(planar_distance(bot.spawn, position) < 4.7 for _, _, position, _ in self.practice_units()):
            return
        self.practice_last_spotted.pop(bot.index, None)
        for buff in tuple(bot.visuals):
            self.clear_bot_visual(bot, buff)
        if 2040 in bot.effects:
            self.send_bot_camouflage(bot, False)
        bot.effects.clear()
        bot.path.clear()
        bot.navigation_goal = None
        bot.cover_plan = None
        bot.flag_role = None
        bot.flag_patrol = None
        bot.flag_patrol_retry_at = 0
        bot.blind_wandering = False
        bot.last_contact = None
        bot.support_ally = bot.support_anchor = bot.support_goal = None
        bot.position = bot.spawn
        bot.encounter_retreating = False
        bot.encounter_heal_at = None
        teammate = next((other for other in self.practice_bots.values()
                         if other.index != bot.index and other.camp == bot.camp), None)
        lane = (bot.roam_lane if self.map_rule == "encounter" else
                (1 - teammate.roam_lane if teammate else random.randrange(2)))
        self.set_practice_bot_route(bot, lane)
        bot.yaw = bot.turret = practice_spawn_yaw(bot.spawn, self.map_width)
        bot.aim_target = bot.turret_command = None
        bot.aim_aligned_at = None
        bot.flank_target = bot.retreat_target = None
        bot.combat_target = bot.target_challenger = None
        bot.target_switch_at = 0
        bot.pursuit_target = None
        bot.pursuit_until = 0
        bot.aim_ready_at = bot.flame_stop_retry_at = 0.0
        bot.hp = bot.loadout["prop"][0]
        bot.rounds = (bot.loadout["magazine"] or bot.loadout["flame"] or (0,))[0]
        bot.velocity = 0
        bot.blocked_since = None
        bot.escape_until = 0
        bot.invincible_until = now + PRACTICE_RESPAWN_PROTECTION
        bot.respawn_at = bot.reload_at = bot.replan_at = 0
        bot.next_fire = now + 1
        root = (bot.yaw + PRACTICE_SPAWN_ROOT_OFFSET) % 360
        self.send(frame(52, 123, pb_uint(1, bot.index) + pb_bytes(2, encode_arena_position(bot.position))
                        + pb_float(3, root)), note="Practice bot respawn position")
        self.send(frame(52, 145, pb_uint(1, bot.index)), note="Practice bot revived")
        self.practice_set_effect(bot.index, PRACTICE_INVINCIBLE_BUFF, bot.index, PRACTICE_RESPAWN_PROTECTION, now)



    def send_practice_report(self):
        scores = ((BIO_BOT_COUNT + 1, 0) if self.map_mode == BIOCHEMICAL_ENTRY else (0,) * len(self.camps))
        body = b"".join(pb_bytes(1, pb_uint(1, camp) + encode_report_fields({3: score}))
                        for camp, score in zip(self.camps, scores))
        loadout = self.arena_loadout
        rows = [(self.player_camp, PRACTICE_PLAYER_ID, loadout)]
        rows.extend((bot.camp, bot.player_id, bot.loadout) for bot in self.practice_bots.values())
        for camp, player_id, data in rows:
            player = (pb_uint(1, camp) + pb_bytes(2, data["name"]) + pb_bytes(3, player_id)
                      + encode_report_fields({0: data["standard"], 4: 0, 7: 0, 23: data["stars"],
                                              41: data["evolution"]}, number=4)
                      + pb_bytes(5, ""))
            body += pb_bytes(2, player)
        self.send(frame(57, 0, body), note="Practice report initialized")

    def update_practice_report(self, player_id, fields):
        self.send(frame(57, 2, pb_bytes(1, player_id) + encode_report_fields(fields)),
                  note="Practice player report")

    def inside_practice_flag(self, position):
        x, _, z = position
        return self.flag_center is not None and math.dist((x, z), self.flag_center) <= self.flag_radius

    def can_claim_practice_flag(self, index):
        return not self.practice_stats(index)["flame"]

    def practice_flag_patrol_goal(self, bot, clearance, now):
        if bot.flag_patrol is not None:
            start, goal = bot.flag_patrol
            if planar_distance(bot.position, goal) <= 0.25:
                bot.flag_patrol = (goal, start)
                return start
            if bot.blocked_since is None or now - bot.blocked_since < 0.35:
                return goal
            bot.flag_patrol = None
        if now < bot.flag_patrol_retry_at:
            return None
        bot.flag_patrol_retry_at = now + 0.45
        x, y, z = bot.position
        length = 2 * self.practice_hull_length(bot.index)
        for scale in (1.0, 0.75, 0.5):
            for offset in (0, 180, 45, -45, 135, -135, 90, -90):
                heading = math.radians(bot.yaw + offset)
                end = (x + math.sin(heading) * length * scale, y, z + math.cos(heading) * length * scale)
                if not self.inside_practice_flag(end) or not self.practice_geometry.clear_path(bot.position, end, clearance):
                    continue
                footprint = hull_footprint(end, math.degrees(heading), self.practice_hull(bot.index))
                if any(footprint_gap(footprint, hull_footprint(position, yaw, self.practice_hull(index))) < 0.08
                       for index, _, position, yaw in self.practice_units()
                       if index != bot.index and planar_distance(end, position) <= length + self.practice_hull_length(index)):
                    continue
                bot.flag_patrol = (bot.position, end)
                bot.blocked_since = None
                bot.escape_until = 0
                return end
        return None

    def update_practice_flag_orders(self, now):
        camp = None
        if (self.practice_battle_deadline is not None and self.practice_flag_threshold is not None
                and 0 < self.practice_battle_deadline - now <= PRACTICE_CAPTURE_RUSH_SECONDS):
            friendly, enemy = self.team_kills()
            if abs(friendly - enemy) >= self.practice_flag_threshold:
                camp = 1 if friendly < enemy else 2
        if camp != self.practice_flag_rush_camp:
            self.practice_flag_rush_camp = camp
            self.rec.write(event="practice_flag_rush", camp=camp, threshold=self.practice_flag_threshold,
                           score=self.team_kills())

    def practice_flag_defense_camp(self):
        capture = self.practice_capture
        if capture is not None and capture.displayed is not None:
            if capture.elapsed[capture.displayed] > PRACTICE_CAPTURE_SECONDS / 2:
                return 2 - capture.displayed
        return None

    def practice_flag_waypoint(self, bot, clearance, now):
        x, z = self.flag_center
        flag = (x, bot.position[1], z)
        if bot.flag_role == "capture":
            bearing = angle_to(flag, bot.position)
            radius = self.flag_radius - 3
        else:
            bearing = angle_to(flag, bot.spawn) + (int(now / 6) % 4 - 1.5) * 35 + 25 * bot.index
            radius = self.flag_radius + 3
        for offset in (0, 30, -30, 60, -60, 90, -90, 135, -135, 180):
            angle = math.radians(bearing + offset)
            point = (x + math.sin(angle) * radius, flag[1], z + math.cos(angle) * radius)
            if self.practice_geometry.clear_path(point, point, clearance):
                return point
        return flag

    def update_practice_capture(self, now):
        if not self.flag_center:
            return None
        occupants = [(index, camp) for index, camp, position, _ in self.practice_units()
                     if self.inside_practice_flag(position) and self.can_claim_practice_flag(index)]
        claimants = {camp for index, camp in occupants if index == 0 or camp == self.practice_flag_rush_camp}
        # Eligible opposing tanks can interrupt a claim. Only ordered AI can start one.
        camps = {camp for _, camp in occupants} if claimants else set()
        return self.practice_capture.update(now, 1 in camps, 2 in camps, self.send)

    def settle_practice_tasks(self):
        if self.practice_settled:
            return
        won = self.practice_winning_camp() == self.player_camp
        mvp = won and self.practice_mvp(self.practice_rows(), self.player_camp) == PRACTICE_PLAYER_ID
        try:
            with self.parts_state.lock:
                previous = self.parts_state.balances
                rank_before = self.parts_state.military_profile()[1]
                research_before = self.parts_state.research_exp
                rewards = self.parts_state.save_task_events({
                    "battles": 1, "wins": int(won), "kills": self.practice_kills,
                    "round_kills": self.practice_kills, "kill_rounds": int(bool(self.practice_kills)),
                    "damage": self.practice_damage_done, "drops": self.practice_drop_count,
                }, battle={"tank": self.arena_loadout.get("tank_id"), "encounter": self.map_rule == "encounter",
                           "deaths": self.practice_deaths, "mvp": int(mvp),
                           "shots": self.practice_shots, "hits": self.practice_hits})
                self.practice_settled = True
                level, rank_after, _, _ = self.parts_state.military_profile()
                self.rank_result = (level, *self.parts_state.tasks["rank_gain"])
                self.rank_report_experience = rank_before, rank_after
                if self.practice_room is not None:
                    self.practice_room.pending_durability = self.arena_loadout.get("tank_id")
                    send = self.practice_room.send
                    self.parts_state.send_balance_changes(previous, send)
                    if rewards:
                        self.parts_state.send_task_reward(rewards, send)
                    if not rewards.get(3) and self.parts_state.research_exp != research_before:
                        send(frame(21, 107, pb_uint(1, self.parts_state.research_exp)))
        except (ValueError, OSError) as exc:
            self.rec.write(event="practice_task_error", message=str(exc))

    def practice_winning_camp(self):
        if self.map_mode == BIOCHEMICAL_ENTRY:
            federal, infected = self.biochemical_alive()
            return 2 if infected > federal else 1
        if self.practice_capture.winner is not None:
            return self.practice_capture.winner + 1
        scores = list(zip(self.team_kills(), self.team_damage()))
        top = max(scores)
        return scores.index(top)+1 if scores.count(top) == 1 else 0

    def practice_rows(self):
        rows = [(PRACTICE_PLAYER_ID, self.player_camp, self.arena_loadout, self.practice_kills,
                 self.practice_damage_done, self.practice_deaths)]
        rows.extend((bot.player_id, bot.camp, bot.loadout, bot.kills, bot.damage, bot.deaths)
                    for bot in self.practice_bots.values())
        return rows

    @staticmethod
    def practice_mvp(rows, winning_camp):
        return max((row for row in rows if row[1] == winning_camp),
                   key=lambda row: (max(1, row[3]) * row[4], row[3]))[0]

    def practice_settlement_frame(self):
        winning_camp = self.practice_winning_camp()
        if not winning_camp:
            return None
        summary = (pb_bytes(1, f"practice-{self.camp_t0}") + pb_uint(2, int(time.time()))
                   + pb_uint(3, self.arena[1]) + pb_uint(4, winning_camp) + pb_uint(6, self.map_mode) + pb_uint(7, 0))
        rows = self.practice_rows()
        mvp = self.practice_mvp(rows, winning_camp)
        records = []
        for player, camp, loadout, kills, damage, deaths in rows:
            # Field values in 42/1 are strings, unlike the live 57/0 report.
            fields = dict.fromkeys((3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 23, 36, 41), 0)
            fields.update({0: loadout["standard"], 1: loadout["paint"], 3: kills, 4: damage,
                           7: deaths, 8: int(player == mvp), 21: loadout["vip"],
                           23: loadout["stars"] * 10, 36: int(player != PRACTICE_PLAYER_ID),
                           41: loadout["evolution"], 15: loadout.get("rank_level", 1)})
            if player == PRACTICE_PLAYER_ID and self.practice_settled:
                fields[15], fields[5], fields[13] = self.rank_result
                fields[42], fields[43] = self.rank_report_experience
            data = pb_bytes(1, loadout["name"]) + pb_bytes(2, player) + pb_uint(3, camp)
            data += b"".join(pb_bytes(4, pb_uint(1, key) + pb_bytes(2, str(value)))
                             for key, value in fields.items())
            records.append(pb_bytes(2, data))
        return frame(42, 1, pb_bytes(1, summary) + b"".join(records))

    def send_practice_plane(self, site, wave):
        x, _, z = site
        direction = random.choice((-1, 1))
        dx, dz = (direction * max(x, self.map_width - x), 0) if wave == 1 else (0, direction * max(z, self.map_width - z))
        start = encode_arena_position((x - dx, 18.0, z - dz))
        end = encode_arena_position((x + dx, 18.0, z + dz))
        self.send(frame(52, 114, pb_uint(1, 1) + pb_bytes(2, start) + pb_bytes(3, end)
                        + pb_uint(4, PRACTICE_AIR_FLY_MS)), note="Practice supply plane")

    def spawn_practice_drop(self, now):
        position = encode_arena_position(self.practice_drop_site)
        self.practice_drop_item = random.choice(tuple(PRACTICE_DROPS))
        name = PRACTICE_DROPS[self.practice_drop_item][0]
        self.send(frame(52, 113, pb_uint(1, self.practice_drop_index) + pb_uint(2, 0)
                        + pb_bytes(3, name) + pb_bytes(4, position) + pb_uint(5, 2)
                        + pb_uint(6, self.practice_drop_item) + pb_uint(7, PRACTICE_DROP_FALL_MS)),
                  note=f"Practice airdrop {self.practice_drop_item}")
        self.practice_drop_lands = now + PRACTICE_DROP_FALL_MS / 1000

    def bot_supply_goal(self, bot, now):
        """Called under practice_hit_lock. Nominate the closest idle vehicle on each team."""
        lands = self.practice_drop_lands
        if (lands is None or self.practice_drop_claimed or not lands <= now < lands + 58
                or not self.arena_active.is_set() or not bot.hp or 3 in bot.effects or 1010 in bot.effects):
            return None
        item = self.practice_drop_item
        # Currency has no AI account. Leave it for the player.
        if item == 1000 or (item == 1004 and bot.hp >= self.practice_property(bot.index, 0, now)):
            return None
        opponent, at = self.practice_engagements.get(bot.index, (None, -math.inf))
        if now - at < 4 and self.practice_health(opponent):
            return None
        site = self.practice_drop_site
        distance = planar_distance(bot.position, site)
        speed = self.practice_property(bot.index, 18, now) / 3600
        if distance > PRACTICE_PICKUP_RADIUS + speed * (lands + 58 - now):
            return None
        if bot.camp == 1 and self.practice_player_hp and planar_distance(self.practice_player_position, site) <= PRACTICE_PICKUP_RADIUS:
            return None
        winner = self.drop_runners.get(bot.camp)
        bid = (distance - (6 if winner == bot.index else 0), bot.index)
        if bid < self.drop_candidates.get(bot.camp, (math.inf, 0)):
            self.drop_candidates[bot.camp] = bid
        if winner != bot.index:
            return None
        if distance > PRACTICE_PICKUP_RADIUS:
            if bot.navigation_goal != site:
                bot.cover_plan = bot.blocked_since = None
                bot.escape_until = bot.replan_at = 0
                bot.roam_entry.clear()
                bot.roam_goal = None
            return site
        name, buff, mods = PRACTICE_DROPS[item]
        self.practice_drop_claimed = True
        self.send(frame(52, 112, pb_uint(1, self.practice_drop_index)), note="AI supply collected")
        if item == 1004:
            self.heal_practice_bot(bot, max(1, self.practice_property(bot.index, 0, now)//4), now)
            self.practice_set_effect(bot.index, buff, bot.index, .5, now)
        else:
            self.add_practice_crew_effect(bot.index, "airdrop", buff, 30, mods, bot.index, now)
        self.rec.write(event="practice_bot_pickup", bot=bot.index, camp=bot.camp,
                       item=item, name=name, distance=round(distance, 2))
        return None

    def claim_practice_drop(self, body):
        try:
            index = required_field(body, 1, 0)
        except ValueError:
            return
        with self.practice_hit_lock:
            now = time.monotonic()
            if (self.practice_drop_lands is None or index != self.practice_drop_index or not self.arena_active.is_set() or not self.practice_player_hp
                    or self.practice_drop_claimed
                    or not self.practice_drop_lands <= now < self.practice_drop_lands + 58):
                return
            x, _, z = self.practice_player_position
            drop_x, _, drop_z = self.practice_drop_site
            distance = math.hypot(x - drop_x, z - drop_z)
            if distance > PRACTICE_PICKUP_RADIUS:
                self.rec.write(event="practice_drop_out_of_range", port=self.port, distance=round(distance, 2))
                return
            item = self.practice_drop_item
            name, buff, mods = PRACTICE_DROPS[item]
            if item == 1000:
                state = self.parts_state
                if state is None:
                    return
                with state.lock:
                    previous = state.balances
                    coins, diamonds, alloy = previous
                    if diamonds >= 2147483647:
                        return
                    state.balances = (coins, diamonds + 1, alloy)
                    try:
                        state.save()
                    except OSError as exc:
                        state.balances = previous
                        self.rec.write(event="practice_drop_save_error", message=str(exc))
                        return
            self.practice_drop_claimed = True
            self.practice_drop_count += 1
            self.send(frame(52, 112, pb_uint(1, index)), note="Practice supply collected")
            healed = 0
            if item == 1000:
                if self.practice_room is not None:
                    self.practice_room.send(frame(38, 1, pb_uint(1, diamonds + 1)))
            elif item == 1004:
                maximum = self.practice_property(0, 0, now)
                healed = max(0, min(maximum - self.practice_player_hp, max(1, maximum // 4)))
                self.practice_set_health(0, self.practice_player_hp + healed)
                if healed:
                    self.show_practice_hero_buff(buff, 0, 0.5, now)
                self.send(pkt_common_message(1, f"恢复 {healed} 点生命"), note="Practice pickup HP")
            else:
                self.add_practice_crew_effect(0, "airdrop", buff, 30, mods, 0, now)
            self.rec.write(event="practice_drop_pickup", port=self.port, item=item, name=name,
                           healed=healed, hp=self.practice_player_hp)

    def update_practice_player_position(self, command, body):
        try:
            position = required_field(body, 2 if command == 1 else 3, 2)
            x, z, height = (struct.unpack("<f", required_field(position, field, 5))[0] for field in (1, 2, 3))
        except (ValueError, struct.error):
            return
        if not all(math.isfinite(value) for value in (x, z, height)):
            return
        with self.practice_hit_lock:
            if not self.practice_player_hp:
                return
            self.practice_player_position = (x, height, z)
            if command in (0, 2):
                try:
                    rotation = struct.unpack("<f", required_field(body, 2, 5))[0]
                except (ValueError, struct.error):
                    return
                if math.isfinite(rotation) and 0 <= rotation <= 359359:
                    # Unity packs root yaw in the thousands and chassis yaw in the remainder.
                    chassis_yaw = int(rotation) % 1000
                    if chassis_yaw < 360:
                        self.practice_player_yaw = chassis_yaw

    def practice_view_distance(self):
        distance = self.arena_loadout["prop"][36] / 100
        return distance * 0.75 if 6 in self.practice_player_damage else distance

    def request_practice_revive(self):
        with self.practice_hit_lock:
            if not self.arena_active.is_set() or self.practice_respawn_at is None:
                return
            if time.monotonic() >= self.practice_respawn_at:
                self.revive_practice_player()
                return
            try:
                if self.parts_state.spend_vip_revive():
                    self.revive_practice_player()
                    return
            except OSError as exc:
                self.rec.write(event="vip_revive_error", message=str(exc))
            self.send(pkt_common_message(msg="请等待倒计时结束后复活"), note="Wait for practice revive")

    def revive_practice_player(self):
        self.practice_respawn_at = None
        self.practice_player_hp = self.arena_loadout["prop"][0]
        self.practice_player_position = self.practice_spawn
        self.practice_player_yaw = self.practice_spawn_yaw
        now = time.monotonic()
        self.practice_invincible_until = now + PRACTICE_RESPAWN_PROTECTION
        self.practice_player_damage.clear()
        self.practice_player_effects.clear()
        self.expire_practice_hero_buffs(math.inf)
        self.send_practice_player_damage()
        self.send_practice_commander_skill(now)
        root_yaw = (self.practice_spawn_yaw + PRACTICE_SPAWN_ROOT_OFFSET) % 360
        self.send(frame(52, 123, pb_uint(1, 0) + pb_bytes(2, encode_arena_position(self.practice_spawn))
                        + pb_float(3, root_yaw)), note="Practice player respawn position")
        self.send(frame(52, 145, pb_uint(1, 0)), note="Practice player revived")
        self.show_practice_hero_buff(PRACTICE_INVINCIBLE_BUFF, 0, PRACTICE_RESPAWN_PROTECTION, now)
        if self.arena_loadout["flame"]:
            self.flame_next_restore = None
            self.flame_last_tick = None
            self.flame_energy = self.arena_loadout["flame"][0]
            self.send_flame_energy("respawn")
        if self.arena_loadout["magazine"]:
            self.magazine_rounds = self.arena_loadout["magazine"][0]
            self.magazine_reload_at = None
            self.magazine_reload_started_at = None
            self.magazine_last_tick = None
            self.send_magazine_count("respawn")

    def show_practice_hero_buff(self, standard, source, duration, now):
        self.clear_practice_hero_buff(standard)
        # The client starts a fresh countdown only when the instance ID changes.
        self.practice_buff_serial += 1
        instance = self.practice_buff_serial
        self.practice_hero_buffs[standard] = (instance, now + duration)
        buff = pb_uint(1, instance) + pb_uint(2, standard) + pb_uint(3, round(duration * 1000)) + pb_uint(4, source)
        self.send(frame(55, 2, pb_bytes(1, buff)), note="Practice hero buff")

    def clear_practice_hero_buff(self, standard):
        previous = self.practice_hero_buffs.pop(standard, None)
        if previous is not None:
            self.send(frame(55, 3, pb_uint(1, previous[0])), note="Practice hero buff removed")

    def expire_practice_hero_buffs(self, now):
        for standard, (instance, end) in tuple(self.practice_hero_buffs.items()):
            if end <= now:
                del self.practice_hero_buffs[standard]
                self.send(frame(55, 3, pb_uint(1, instance)), note="Practice hero buff expired")

    def send_practice_player_damage(self, now=None):
        active = self.practice_player_damage
        now = time.monotonic() if now is None else now
        base = self.arena_loadout["prop"]
        props = {prop: self.practice_property(0, prop, now)
                 for prop in (0, 1, 2, 18, 19, 21, 22, 23, 24, 26, 38) if prop in base}
        props[21] = max(1, props[21] - self.practice_crew_modifier(0, "accuracy", now))
        props[18] = props[18] * 3 // 4 if 7 in active else props[18]
        if self.practice_gunner_injured(0, now):
            props[26] = max(1, props[26] * 3 // 4)
        props[36] = round(self.practice_view_distance() * 100)
        effects = self.practice_player_effects
        if effects.get(REFINED_FUEL_ITEM, 0) > now:
            props[18] *= 2
        flags = ((0, 3 in active), (1, not self.practice_player_can_fire(now)),
                 (2, False), (3, effects.get(TURRET_LOCK_SHELL_ITEM, 0) > now), (5, 1010 in effects))
        payload = encode_fight_properties(props) + b"".join(
            pb_bytes(2, pb_uint(1, flag) + pb_uint(2, value)) for flag, value in flags)
        self.send(frame(53, 2, payload), note="Practice damage controls")


VERSION = "1.6.8"


def serve_one(base, port, host, addr_host, addr_port, rec, stop,
              depot=None, depot_speed=1.0, match_start=None, arena=None,
              ready_probe=None, arena_login_fail=None, camp_seq=None,
              arena_end=None, match_start_repeat=False, arena_end_used=None, arena_end_repeat=False,
              arena_appear=0.0, parts_state=None):
    ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        ls.bind((host, port))
    except OSError as e:
        rec.write(event="error", port=port, message="bind failed: %s" % e)
        return
    ls.listen(8)
    ls.settimeout(0.5)
    rec.write(event="listen", port=port, host=host)
    while not stop.is_set():
        try:
            sock, peer = ls.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        rec.accepts += 1
        rec.write(event="accept", port=port, peer="%s:%d" % peer)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn = Conn(sock, port, base, "%s:%d" % peer, rec, (addr_host, addr_port),
                    depot=depot, depot_speed=depot_speed, match_start=match_start,
                    arena=arena, ready_probe=ready_probe,
                    arena_login_fail=arena_login_fail, camp_seq=camp_seq,
                    arena_end=arena_end, match_start_repeat=match_start_repeat,
                    arena_end_used=arena_end_used, arena_end_repeat=arena_end_repeat,
                    arena_appear=arena_appear, parts_state=parts_state)

        def run(c=conn, p=port):
            try:
                if p == base:
                    # 探针时序：服务端先说话，50ms 间隔
                    c.send(pkt_ready(), note="READY")
                    time.sleep(0.05)
                    c.send(pkt_version(VERSION), note="VERSION")
                    time.sleep(0.05)
                    c.send(pkt_svrlist(addr_host, addr_port, "第一战列", "单机测试版"),
                           note="SVRLIST advertise=%s:%d" % (addr_host, addr_port))
                elif p == base + 1:
                    time.sleep(0.5)
                    c.send(pkt_room_login_ok(), note="ROOMLOGINOK")
                elif p == base + 2:
                    # 战场连接：客户端连上后一个字节都不发，等这边先开口（对照车库端口也是服务端先发）。
                    # 50/100 SM_ARENA_READY 空体 → 客户端回 50/1 TCM_ARENA_LOGIN
                    time.sleep(0.2)
                    c.send(pkt_arena_ready(), note="ARENAREADY")
                c.pump()
            except Exception as e:  # 单条连接炸掉不该带走整个端点
                rec.write(event="error", port=p, message="%s: %s" % (type(e).__name__, e))
            finally:
                try:
                    c.sock.close()
                except OSError:
                    pass
                if c.parts_state is not None and c.parts_state.supply_enabled and p == base + 1:
                    with c.parts_state.lock:
                        c.parts_state.supply_clients.discard(c)

        threading.Thread(target=run, daemon=True).start()
    ls.close()


def parse_arena_end(text):
    """解析 --arena-end：`30:32` = 51/101 之后第 30 秒发 52/100、第 32 秒发 52/101。

    两个都是空包，缺一不可：100 置 sGameStart=true，101 才走得进 GameEnd()；
    只发 101 会被 ArenaPlayerManager.cs:698 的 guard 直接 return（C06 实证要避开）。
    返回 (start_s, end_s) 或 None。
    """
    text = (text or "").strip()
    if not text:
        return None
    parts = [x for x in text.split(":") if x.strip() != ""]
    if len(parts) == 1:
        # 单段 ":20" / "20" = 只发 52/101、不发 52/100（C06 二分：sGameStart 保持
        # false，GameEnd 的 guard 直接 return，用来区分卡在 52/101 消息处理
        # 还是卡在 GameEnd 清理本体）。
        return (None, float(parts[0]))
    if len(parts) != 2:
        raise ValueError("--arena-end 要写成 起始秒:结束秒 或 单段 结束秒，收到 %r" % text)
    start, end = float(parts[0]), float(parts[1])
    if end < start:
        raise ValueError("--arena-end 的 52/101 不能在 52/100 之前：%r" % text)
    return (start, end)


class OfflineSupplyHandler(socketserver.StreamRequestHandler):
    def handle(self):
        peer = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        _, uid, _ = struct.unpack("3i", peer)
        if uid != os.geteuid():
            return
        self.request.settimeout(2)
        try:
            command = self.rfile.readline(32).decode("ascii")
            if command == "status\n":
                reply = self.server.state.supply_request(None)
            elif command.startswith("claim ") and command.endswith("\n"):
                reply = self.server.state.supply_request(command[6:-1])
                self.server.rec.write(event="offline_supply", outcome=reply["outcome"],
                                      tier=reply["tier"], balances=reply["balances"])
            else:
                raise ValueError("invalid supply request")
        except (ValueError, OSError) as exc:
            reply = {"error": str(exc)}
        self.wfile.write(json.dumps(reply).encode("ascii") + b"\n")


def run_server(args):
    rec = Recorder(args.log, log_heartbeat=args.seconds != 0)
    stop = threading.Event()
    ports = [p for p in (args.port, args.port + 1, args.port + 2) if p > 0]
    mode = getattr(args, "depot", "none")
    speed = getattr(args, "depot_speed", 1.0)
    depot_file = getattr(args, "depot_file", "")
    all_stages = load_depot(depot_file or default_depot_path()) if mode != "none" else []
    depot = depot_plan(all_stages, mode)
    parts_path = getattr(args, "parts_save", None)
    catalog_path = getattr(args, "parts_catalog", None)
    catalog = json.loads(Path(catalog_path).read_text(encoding="utf-8")) if catalog_path else None
    supply_path = getattr(args, "supply_socket", None)
    parts_state = DepotPartsState(depot, parts_path, catalog, bool(supply_path or getattr(args, "offline_supply", False))) if parts_path else None
    delay = getattr(args, "match_start_delay", 0.0)
    ms_host = getattr(args, "match_start_host", "") or args.advertise_host
    match_start = (ms_host, args.port + 2, delay) if delay > 0 else None
    arena_mode = getattr(args, "arena", "full")
    arena_mapid = getattr(args, "arena_mapid", 52)
    arena_self_delay = getattr(args, "arena_self_delay", 3.0)
    arena_hero_ready = getattr(args, "arena_hero_ready", True)
    if isinstance(arena_hero_ready, str):
        arena_hero_ready = (arena_hero_ready == "true")
    arena_hero_progress = getattr(args, "arena_hero_progress", 100)
    arena_login_fail = getattr(args, "arena_login_fail", "") or ""
    arena = (arena_mode, arena_mapid, arena_self_delay, arena_hero_ready, arena_hero_progress)
    camp_seq = parse_camp_seq(getattr(args, "camp_seq", "") or "")
    arena_end = parse_arena_end(getattr(args, "arena_end", "") or "")
    match_start_repeat = bool(getattr(args, "match_start_repeat", False))
    arena_end_used = threading.Event()
    arena_end_repeat = bool(getattr(args, "arena_end_repeat", False))
    arena_appear = float(getattr(args, "arena_appear", 0.0) or 0.0)
    ready_mode = getattr(args, "ready_probe", "none")
    ready_gap = getattr(args, "ready_probe_gap", 0.6)
    ready_between = getattr(args, "ready_probe_between", 1.2)
    ready_probe = (0, ready_gap, ready_between) if ready_mode == "false-then-true" else None
    rec.write(event="start", bind=args.bind, ports=ports,
              advertise="%s:%d" % (args.advertise_host, args.advertise_port),
              seconds=args.seconds,
              depot=mode, depot_stages=len(depot), depot_speed=speed,
              depot_bytes=sum(len(p) for _, p in depot),
              depot_file=(depot_file or default_depot_path()) if mode != "none" else None,
               match_start=("%s:%d after %.1fs" % (ms_host, args.port + 2, delay))
              if match_start else None,
              arena=("%s mapid=%d self_hero_after=%.1fs hero_ready=%s hero_progress=%d"
                     % (arena_mode, arena_mapid, arena_self_delay,
                        arena_hero_ready, arena_hero_progress)) if arena_mode != "none" else None,
             ready_probe=("Index=0 false then true, gap=%.1fs between=%.1fs"
                          % (ready_gap, ready_between)) if ready_probe else None,
             arena_end=("%s52/101 @%.1fs" % ("" if arena_end[0] is None else "52/100 @%.1fs, " % arena_end[0],
                                arena_end[1])) if arena_end else None,
             match_start_repeat=match_start_repeat,
             arena_end_repeat=arena_end_repeat,
             arena_appear=("52/111 after %.1fs" % arena_appear) if arena_appear else None,
             arena_login_fail=(arena_login_fail or None))
    threads = [
        threading.Thread(target=serve_one,
                         args=(args.port, p, args.bind, args.advertise_host,
                               args.advertise_port, rec, stop, depot, speed, match_start,
                               arena, ready_probe, arena_login_fail, camp_seq,
                               arena_end, match_start_repeat, arena_end_used,
                               arena_end_repeat, arena_appear, parts_state),
                         daemon=True)
        for p in ports
    ]
    supply_server = None
    if supply_path:
        if parts_state.balances is None:
            raise ValueError("offline supply requires a depot wallet")
        supply_endpoint = Path(supply_path)
        if supply_endpoint.is_socket():
            supply_endpoint.unlink()
        supply_server = socketserver.UnixStreamServer(supply_path, OfflineSupplyHandler)
        supply_endpoint.chmod(0o600)
        supply_server.state = parts_state
        supply_server.rec = rec
        supply_thread = threading.Thread(target=supply_server.serve_forever, daemon=True)
        supply_thread.start()
    for t in threads:
        t.start()
    listener_failed = False
    try:
        deadline = None if args.seconds == 0 else time.monotonic() + args.seconds
        while deadline is None or time.monotonic() < deadline:
            if not all(thread.is_alive() for thread in threads):
                listener_failed = True
                rec.write(event="error", message="listener exited before shutdown")
                break
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\n中断")
    stop.set()
    if supply_server is not None:
        supply_server.shutdown()
        supply_server.server_close()
        supply_endpoint.unlink(missing_ok=True)
    time.sleep(0.6)
    rec.write(event="finished", accepts=rec.accepts, packets=rec.packets)
    rec.close()
    if listener_failed:
        return 3
    return 0 if rec.accepts else 2


# ── 自测（不碰设备，纯本机验协议实现）──────────────────────────────────


def main():
    ap = argparse.ArgumentParser(description="最小握手测试端点")
    ap.add_argument("--bind", default="127.0.0.1", help="监听地址（对外测就填本机网卡 IP）")
    ap.add_argument("--port", type=int, default=19100, help="登录端口，同时开 +1 +2")
    ap.add_argument("--advertise-host", default="127.0.0.1",
                    help="SVRLIST 里告诉客户端的地址；跑在另一台设备上时必须填本机 IP")
    ap.add_argument("--advertise-port", type=int, default=0,
                    help="SVRLIST 里的端口，0 表示用 --port+1")
    ap.add_argument("--depot", choices=["none", "summoner", "full"], default="none",
                    help="收到 20/1 之后推什么：none 不推 / summoner 只推 21/100 / full 推 14 帧参照序列")
    ap.add_argument("--depot-file", default="",
                    help="depot 包表 json，默认用脚本同目录的 最小握手端点_depot包.json")
    ap.add_argument("--depot-speed", type=float, default=1.0,
                    help="depot 延时倍数（只缩等待，不改顺序与字节），1.0 = 探针原速")
    ap.add_argument("--match-start-delay", type=float, default=0.0,
                    help="收到 25/1 之后多少秒发 25/102（指到 --port+2）；0 = 不发，C01-02 用 0")
    ap.add_argument("--match-start-host", default="",
                    help="25/102 里给的地址；默认等于 --advertise-host。改包版把 SERVER_IP 设成 127.0.0.1 时传 127.0.0.1 才会走 DNAT")
    ap.add_argument("--arena", choices=["none", "begin", "full"], default="full",
                    help="收到 50/1 之后推什么：none 不推 / begin 只推 51/101 LOAD_BEGIN / full 再推 52/110 SELF_HERO")
    ap.add_argument("--arena-mapid", type=int, default=52,
                    help="51/101 里的 mapid，落到 scene{mapid:000}；APK 里现有的有 050/052/061/064/066/072/073/077/079/083/088/099")
    ap.add_argument("--arena-self-delay", type=float, default=3.0,
                    help="收到 50/1 之后多少秒发 52/110（只对 --arena full 有效）")
    ap.add_argument("--arena-hero-ready", choices=["true", "false"], default="true",
                    help="51/101 里 hero 的 field5 LoadReady 初值；C02-02 干净对照要 false，让加载行先暗着")
    ap.add_argument("--arena-hero-progress", type=int, default=100,
                    help="51/101 里 hero 的 field6 Progress 初值；配合 --arena-hero-ready false 用 0")
    ap.add_argument("--camp-seq", default="",
                    help="254 定时表：分号隔开每条，冒号分段，文案放最后一段（可含冒号，{br} 表换行）。0 消息 延时:0:MsgType:文案；1 计时 延时:1:ID:TimeCount:文案；2 倒计时 延时:2:ID:TimeCount:TimeTotal:文案；3 取消 延时:3:ID。延时相对 51/101 那一刻")
    ap.add_argument("--arena-end", default="",
                    help="52/100+52/101 定时表：`起始秒:结束秒`，都相对 51/101。100 必须早于 101（只发 101 会被客户端 guard 挡掉）。C06 回库用")
    ap.add_argument("--match-start-repeat", action="store_true",
                    help="每次收到 25/1 都回 25/102（默认只回第一条）。同进程开第二局必须开")
    ap.add_argument("--arena-end-repeat", action="store_true",
                    help="每条战场连接各发一次 arena-end（默认只在本进程第一条战场连接发）。同进程开第二局必须开")
    ap.add_argument("--arena-appear", type=float, default=0.0,
                    help="51/101 之后多少秒补发 52/111 APPEAR（名册里的 Index=0、camp=1）。0 = 不发。C06 第二轮用 6.0，落在 52/110 之后、52/100 之前")
    ap.add_argument("--arena-login-fail", default="",
                    help="非空则收到 50/1 后不发 51/101，改发 50/101 TSM_ARENA_LOGINFAIL，把这个字符串放进 errmsg（C02-03 第三组）")
    ap.add_argument("--ready-probe", choices=["none", "false-then-true"], default="none",
                    help="收到 51/1 之后推不推 51/105：none 不推 / false-then-true 对 Index=0 先发 Ready=false 再发 true（C02-02）")
    ap.add_argument("--ready-probe-gap", type=float, default=0.6,
                    help="收到 51/1 之后多少秒发第一条 51/105（Ready=false）")
    ap.add_argument("--ready-probe-between", type=float, default=1.2,
                    help="Ready=false 与 Ready=true 之间隔多久")
    ap.add_argument("--seconds", type=int, default=120, help="总时长秒数，0 表示持续运行")
    ap.add_argument("--parts-save", help="本地配件装配状态文件，配合 --depot full 使用")
    ap.add_argument("--parts-catalog", help="按车型标准 ID 索引的本地配件和槽位表")
    ap.add_argument("--offline-supply", action="store_true", help="Enable in-game supply without a control socket")
    ap.add_argument("--supply-socket", help="仅本机同用户可访问的离线补给 Unix 套接字")
    ap.add_argument("--log", help="jsonl 路径，必须不存在（每次换名）")
    ap.add_argument("--selftest", action="store_true", help="本机自测协议实现")
    args = ap.parse_args()


    if args.seconds < 0:
        ap.error("--seconds 不能为负数")
    if not args.log:
        ap.error("--log 必填（每次换文件名，不覆盖旧证据）")
    if args.advertise_port == 0:
        args.advertise_port = args.port + 1
    if args.depot_speed <= 0:
        ap.error("--depot-speed 必须大于 0")
    if args.parts_save and args.depot != "full":
        ap.error("--parts-save 需要 --depot full")
    if args.supply_socket and (not args.parts_save or args.bind != "127.0.0.1"):
        ap.error("--supply-socket 需要本地存档和 127.0.0.1 监听")
    if args.depot != "none" and not (args.depot_file or default_depot_path()):
        ap.error("--depot %s 需要包表" % args.depot)
    try:
        return run_server(args)
    except ValueError as e:
        ap.error(str(e))


if __name__ == "__main__":
    sys.exit(main())

