"""
Tests for data the PoB importer used to drop (see the import_pob issue):

  - config inputs inside the active <ConfigSet> (quest rewards, boss config)
  - ascendancy nodes, which PoB lists among the passive tree nodes
  - item mods without "+" or "%" ("Adds 6 to 13 Physical Damage")
  - PoB's own calculated stats (<PlayerStat>)
  - only the active tree spec / skill set / item set; skill group source
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.pob.importer import PoBImporter

# Master at Arms node ids from data/game/ascendancies/nodes.json (PoE2 1.0):
# 62386 = "Master at Arms" (start), 30726 = "Formative Years" (notable),
# 34463 = "Passive Points" (small). 2455 and 2847 are main-tree nodes.
BUILD_XML = """<PathOfBuilding>
  <Build level="67" className="Duelist" ascendClassName="Master at Arms" mainSocketGroup="1">
    <PlayerStat stat="Life" value="1621"/>
    <PlayerStat stat="FireResist" value="25"/>
    <PlayerStat stat="TotalDPS" value="1234.5"/>
    <MinionStat stat="Life" value="300"/>
  </Build>
  <Tree activeSpec="2">
    <Spec title="Old" nodes="1,2,3" treeVersion="0_5"/>
    <Spec title="Current" nodes="2455,2847,62386,30726,34463" treeVersion="1_0"/>
  </Tree>
  <Skills activeSkillSet="2">
    <SkillSet id="1">
      <Skill enabled="true"><Gem nameSpec="Old Skill" level="1" quality="0"/></Skill>
    </SkillSet>
    <SkillSet id="2">
      <Skill enabled="true" slot="Weapon 1"><Gem nameSpec="Cyclone" level="15" quality="0"/></Skill>
      <Skill enabled="true" source="Tree:30726"><Gem nameSpec="Blood of the Arena" level="1" quality="0"/></Skill>
    </SkillSet>
  </Skills>
  <Items activeItemSet="2">
    <Item id="1">
			Rarity: RARE
Empyrean Vise
Detailed Mitts
Armour: 238
Unique ID: abc
Item Level: 75
Quality: 0
Sockets: S
Rune: None
LevelReq: 53
Implicits: 0
+122 to Armour
Adds 6 to 13 Physical Damage to Attacks
Gain 35 Mana per enemy killed
{crafted}+113 to maximum Life
			<ModRange id="1" range="0.5"/>
    </Item>
    <Item id="2">
			Rarity: UNIQUE
Greentusk
Sanctuary Sword
Selected Variant: 2
Implicits: 1
Parried lasts for an additional +2 seconds
Adds 9 to 20 Physical Damage
{variant:1}Old variant line
{variant:2}New variant line
Engage applies Parried on Hit while in Off-hand
Corrupted
    </Item>
    <ItemSet id="1"><Slot name="Gloves" itemId="2"/></ItemSet>
    <ItemSet id="2"><Slot name="Gloves" itemId="1"/><Slot name="Weapon 1" itemId="2"/></ItemSet>
  </Items>
  <Config activeConfigSet="2">
    <Input name="legacyTopLevel" boolean="true"/>
    <ConfigSet id="1" title="Mapping">
      <Input name="enemyIsBoss" string="None"/>
    </ConfigSet>
    <ConfigSet id="2" title="Bossing">
      <Input name="enemyIsBoss" string="Pinnacle"/>
      <Input name="questAct 4Halls Of The DeadNgamahu's Test" string="+5% to Fire Resistance"/>
    </ConfigSet>
  </Config>
</PathOfBuilding>"""


def _build() -> dict:
    return PoBImporter().import_xml_sync(BUILD_XML)


# --- config ------------------------------------------------------------------


def test_config_reads_active_config_set():
    config = _build()["config"]
    assert config["questAct 4Halls Of The DeadNgamahu's Test"] == "+5% to Fire Resistance"
    assert config["enemyIsBoss"] == "Pinnacle"  # active set, not set 1


def test_config_still_reads_inputs_directly_under_config():
    assert _build()["config"]["legacyTopLevel"] == "true"


# --- tree --------------------------------------------------------------------


def test_tree_uses_active_spec():
    tree = _build()["tree"]
    assert tree["allocated_nodes"] == [2455, 2847, 62386, 30726, 34463]
    assert tree["tree_version"] == "1_0"


def test_tree_splits_out_ascendancy_nodes():
    tree = _build()["tree"]
    by_id = {n["id"]: n for n in tree["ascendancy_nodes"]}
    assert set(by_id) == {62386, 30726, 34463}
    assert by_id[30726]["name"] == "Formative Years"
    assert by_id[30726]["ascendancy"] == "Master at Arms"
    assert by_id[62386]["kind"] == "start"
    assert tree["passive_nodes"] == [2455, 2847]
    assert tree["total_points"] == 2


def test_ascendancy_points_exclude_the_free_start_node():
    assert _build()["tree"]["ascendancy_points"] == 2


# --- items -------------------------------------------------------------------


def _item(name: str) -> dict:
    return next(i for i in _build()["items"] if i["name"] == name)


def test_mods_keep_lines_without_plus_or_percent():
    mods = _item("Empyrean Vise")["mods"]
    assert "Adds 6 to 13 Physical Damage to Attacks" in mods
    assert "Gain 35 Mana per enemy killed" in mods


def test_mods_exclude_header_lines_and_strip_markup():
    item = _item("Empyrean Vise")
    assert item["mods"] == [
        "+122 to Armour",
        "Adds 6 to 13 Physical Damage to Attacks",
        "Gain 35 Mana per enemy killed",
        "+113 to maximum Life",
    ]
    assert item["implicit_mods"] == []


def test_mods_split_implicits_keep_wording_without_digits_and_flags():
    item = _item("Greentusk")
    assert item["implicit_mods"] == ["Parried lasts for an additional +2 seconds"]
    assert "Engage applies Parried on Hit while in Off-hand" in item["explicit_mods"]
    assert "Corrupted" not in item["mods"]
    assert item["corrupted"] is True


def test_mods_keep_only_the_selected_variant():
    mods = _item("Greentusk")["mods"]
    assert "New variant line" in mods
    assert "Old variant line" not in mods


def test_mods_fallback_without_implicits_line():
    item = PoBImporter()._parse_item_text(
        "Rarity: RARE\nTest Robe\nItem Level: 80\n+100 to maximum Life"
    )
    assert item["mods"] == ["+100 to maximum Life"]


def test_items_use_active_item_set_for_slots():
    assert _item("Empyrean Vise")["slot"] == "Gloves"
    assert _item("Greentusk")["slot"] == "Weapon 1"


# --- skills ------------------------------------------------------------------


def test_skills_use_active_skill_set_only():
    names = [s["gems"][0]["name"] for s in _build()["skills"]]
    assert names == ["Cyclone", "Blood of the Arena"]


def test_skills_keep_source_of_granted_groups():
    skills = {s["gems"][0]["name"]: s for s in _build()["skills"]}
    assert skills["Blood of the Arena"]["source"] == "Tree:30726"
    assert skills["Cyclone"]["source"] is None


def test_skills_without_skill_set():
    xml = '<PathOfBuilding><Skills><Skill><Gem nameSpec="Fireball"/></Skill></Skills></PathOfBuilding>'
    skills = PoBImporter().import_xml_sync(xml)["skills"]
    assert [s["gems"][0]["name"] for s in skills] == ["Fireball"]


# --- stats -------------------------------------------------------------------


def test_stats_come_from_pob_player_and_minion_stats():
    stats = _build()["stats"]
    assert stats["player"] == {"Life": 1621, "FireResist": 25, "TotalDPS": 1234.5}
    assert stats["minion"] == {"Life": 300}


def test_stats_note_when_build_has_none():
    xml = '<PathOfBuilding><Build level="1" className="Witch"/></PathOfBuilding>'
    stats = PoBImporter().import_xml_sync(xml)["stats"]
    assert "player" not in stats
    assert "note" in stats
