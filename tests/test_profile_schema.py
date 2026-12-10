"""文件格式設定檔的格式檢查（app/profile/schema.py、loader.py、fmt.py）：每一條檢查規則、不認得的鍵、
佔位字白名單、整數 / 浮點數不轉型、凍結。不需要資料庫。"""

import copy
import dataclasses
import json
import os
import re
import shutil
import tomllib
from types import MappingProxyType

import pytest

from app import profile
from app.profile import fmt, schema
from app.profile.loader import BUILTIN_DIR, ProfileError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_DIR = os.path.join(ROOT, "tests", "profiles", "demo")


def _raw(d):
    with open(os.path.join(d, "profile.toml"), "rb") as fh:
        return tomllib.load(fh)


def _seeds(d):
    return {k: json.load(open(os.path.join(d, "seed", f"{k}.json"), encoding="utf-8"))
            for k in ("checklist", "screenshot_sections")}


CFXD_RAW = _raw(BUILTIN_DIR / "cfxd")
CFXD_SEEDS = _seeds(BUILTIN_DIR / "cfxd")
DEMO_RAW = _raw(DEMO_DIR)
DEMO_SEEDS = _seeds(DEMO_DIR)


def cfxd():
    return copy.deepcopy(CFXD_RAW)


def demo():
    return copy.deepcopy(DEMO_RAW)


def errors(raw, seeds=None):
    _, errs = schema.build(raw, seeds=seeds)
    return errs


def assert_error(raw, path, pattern="", seeds=None):
    errs = errors(raw, seeds)
    hits = [m for p, m in errs if p == path and re.search(pattern, m)]
    assert hits, f"沒有 {path} 的錯誤（{pattern}）；實際：{errs}"


# ---------------------------------------------------------------- 正確的設定檔


def test_builtin_and_demo_valid():
    assert errors(cfxd(), CFXD_SEEDS) == []
    assert errors(demo(), DEMO_SEEDS) == []
    assert profile.builtin_ids() == ["cfxd"]
    p = profile.load_builtin("cfxd")
    assert p.source == "builtin" and not p.external and len(p.sha256) == 64
    d = profile.load_dir(DEMO_DIR)
    assert d.source == DEMO_DIR and d.external and d.id == "demo"
    assert schema.model_errors(p) == [] and schema.model_errors(d) == []


# ---------------------------------------------------------------- 結構


@pytest.mark.parametrize("mutate,path", [
    (lambda r: r.update(extra=1), "extra"),
    (lambda r: r["identity"].update(nickname="x"), "identity.nickname"),
    (lambda r: r["sheets"][1]["columns"].update(extra="P"), "sheets[1].columns.extra"),
    (lambda r: r["records"]["issue"]["fields"][0].update(width=3), "records.issue.fields[0].width"),
    (lambda r: r["workbook"]["alarm_summary"]["columns"].update(extra="J"), "workbook.alarm_summary.columns.extra"),
    (lambda r: r["ui"]["section_titles"].update(s5="x"), "ui.section_titles.s5"),
    (lambda r: r["cover"]["layout"].update(other_top=1.0), "cover.layout.other_top"),
])
def test_unknown_keys_rejected(mutate, path):
    raw = cfxd()
    mutate(raw)
    assert_error(raw, path, "不認得的設定")


@pytest.mark.parametrize("path", ["identity", "doc_sequence.base_seq", "sheets[1].columns.note", "pdf.title",
                                  "workbook.alarm_summary.first_row", "records.shift.section_title", "ocr.regions",
                                  "checks.approver_required", "ui.short_doc_no_parts", "seed.checklist"])
def test_required_keys(path):
    raw = cfxd()
    node = raw
    parts = re.findall(r"[^.\[\]]+", path)
    for k in parts[:-1]:
        node = node[int(k)] if k.isdigit() else node[k]
    del node[parts[-1]]
    assert_error(raw, path, "缺少必要的設定")


def test_types_checked():
    raw = cfxd()
    raw["doc_sequence"]["base_seq"] = "387"
    raw["report"]["narrative"] = "yes"
    raw["doc_sequence"]["base_date"] = "2025-06-12"
    raw["sheets"][0]["columns"]["normal"] = "f"
    raw["workbook"]["alarm_summary"]["date_cell"] = "I0"
    raw["sheets"][1]["columns"]["note"] = "O1"
    errs = dict(errors(raw))
    assert set(errs) >= {"doc_sequence.base_seq", "report.narrative", "doc_sequence.base_date",
                         "sheets[0].columns.normal", "workbook.alarm_summary.date_cell", "sheets[1].columns.note"}


def test_profile_format_and_id():
    raw = cfxd()
    raw["id"] = "CFXD"
    assert_error(raw, "id", "小寫")
    raw = cfxd()
    raw["profile_format"] = 2
    assert_error(raw, "profile_format", "支援 1")


# ---------------------------------------------------------------- 文件編號


def test_doc_numbers_rules():
    raw = cfxd()
    raw["doc_numbers"] = []
    assert_error(raw, "doc_numbers", "1～2")
    raw = cfxd()
    raw["doc_numbers"].append(copy.deepcopy(raw["doc_numbers"][0]))
    assert_error(raw, "doc_numbers", "1～2")
    raw = cfxd()
    raw["doc_numbers"][1]["field"] = "doc_no"
    assert_error(raw, "doc_numbers", "重複")
    raw = cfxd()
    raw["doc_numbers"] = [raw["doc_numbers"][1]]
    assert_error(raw, "doc_numbers[0].field", "doc_no")
    raw = cfxd()
    raw["doc_numbers"][0]["field"] = "other_no"
    assert_error(raw, "doc_numbers[0].field", "其中之一")
    raw = cfxd()
    raw["doc_numbers"][0]["import_regex"] = r"CFXD-SCA-RLY-DPR-\d{5}"
    assert_error(raw, "doc_numbers[0].import_regex", "不符")
    raw = cfxd()
    raw["doc_numbers"][0]["format"] = "X" * 60 + "-{seq:06d}"
    raw["doc_numbers"][0]["import_regex"] = r"X+-\d{6}"
    assert_error(raw, "doc_numbers[0].format", "64")
    raw = cfxd()
    raw["doc_numbers"][0]["import_missing"] = "ignore"
    assert_error(raw, "doc_numbers[0].import_missing", "warn / auto")
    raw = cfxd()
    raw["doc_numbers"][0]["format"] = "DOC-{date}"
    assert_error(raw, "doc_numbers[0].format", r"不允許的佔位字 \{date\}")
    raw = cfxd()
    raw["doc_numbers"][0]["import_regex"] = "CFXD-(\\d{6}"
    assert_error(raw, "doc_numbers[0].import_regex", "正規表示式錯誤")


def test_contractor_regex_search_only():
    """第二個編號的 import_regex 只要求 search（承包商編號的寬鬆比對，與 v5.0.0 相同）。"""
    raw = cfxd()
    raw["doc_numbers"][1]["import_regex"] = r"CFXD SLA-RP-\d{6}"
    assert errors(raw) == []
    raw["doc_numbers"][0]["import_regex"] = r"SCA-RLY-DPR-\d{6}"
    assert_error(raw, "doc_numbers[0].import_regex", "不符")


def test_doc_values_single_number():
    import datetime as dt

    p = profile.load_dir(DEMO_DIR)
    d = dt.date(2026, 3, 2)
    assert p.seq(d) == 61
    assert p.doc_values(d) == {"doc_no": "DEMO-RP-000061", "contractor_doc_no": ""}
    assert p.contractor_doc_no(d) == "" and p.doc_number("contractor_doc_no") is None


# ---------------------------------------------------------------- 工作表與活頁簿


def test_sheet_rules():
    raw = cfxd()
    raw["sheets"] = []
    assert_error(raw, "sheets", "1～8")
    raw = cfxd()
    raw["sheets"] = [copy.deepcopy(raw["sheets"][0]) for _ in range(9)]
    assert_error(raw, "sheets", "1～8")
    raw = cfxd()
    raw["sheets"][1]["key"] = "Soft"
    assert_error(raw, "sheets[1].key", "小寫")
    raw = cfxd()
    raw["sheets"][1]["key"] = "a" * 17
    assert_error(raw, "sheets[1].key", "1～16")
    raw = cfxd()
    raw["sheets"][1]["key"] = "new"
    assert_error(raw, "sheets[1].key", "保留字")
    raw = cfxd()
    raw["sheets"][1]["key"] = "vm"
    assert_error(raw, "sheets[1].key", "重複")
    raw = cfxd()
    raw["sheets"][1]["workbook_sheet"] = "Apps"
    assert_error(raw, "sheets[1].workbook_sheet", "print_sheets")
    raw = cfxd()
    raw["workbook"]["alarm_summary"]["sheet"] = "Alarms"
    assert_error(raw, "workbook.alarm_summary.sheet", "print_sheets")
    raw = cfxd()
    raw["workbook"]["header_labels"].pop("revision")
    assert_error(raw, "workbook.header_labels.revision", "缺少")


def test_sheet_helpers():
    p = profile.load_builtin("cfxd")
    assert p.sheet("physical").show_location is True
    with pytest.raises(KeyError):
        p.sheet("nope")
    assert list(p.sheet_titles()) == ["vm", "software", "physical", "pi"]
    assert p.alarm_categories()["physical"] == "Physical Devices"
    d = profile.load_dir(DEMO_DIR)
    assert d.check_cols() == {"software": ("Software", "E", "F", "G", "H"),
                              "physical": ("Physical devices", "F", "G", "H", "I")}
    a = d.workbook.alarm_summary
    assert (a.date_cell, a.time_cell, a.revision_cell, a.author_cell, a.first_row) == ("H2", "H3", "H4", "H5", 8)


# ---------------------------------------------------------------- 紀錄欄位


def test_record_rules():
    raw = cfxd()
    raw["records"]["issue"]["fields"][0]["kind"] = "image"
    assert_error(raw, "records.issue.fields[0].kind", "text / photo")
    raw = cfxd()
    raw["records"]["issue"]["fields"][0].update(kind="photo", image_height=100)
    assert_error(raw, "records.issue.fields", "不能有")
    raw = cfxd()
    raw["records"]["onsite"]["fields"][0].update(kind="photo", image_height=100)
    assert_error(raw, "records.onsite.fields", "最多一個")
    raw = cfxd()
    raw["records"]["true_alarm"]["fields"][6]["kind"] = "text"
    raw["records"]["true_alarm"]["fields"][6].pop("image_height")
    assert_error(raw, "records.true_alarm.fields", "剛好有一個 kind")
    raw = cfxd()
    raw["records"]["onsite"]["fields"][5].pop("image_height")
    assert_error(raw, "records.onsite.fields[5].image_height", "必須設定")
    raw = cfxd()
    raw["records"]["system_update"]["fields"][0]["main"] = False
    assert_error(raw, "records.system_update.fields", "main")
    raw = cfxd()
    raw["records"]["issue"]["fields"][0]["main"] = True
    assert_error(raw, "records.issue.fields", "目前 2 個")
    raw = cfxd()
    raw["records"]["shift"]["rows"][0]["value"] = "boss"
    assert_error(raw, "records.shift.rows[0].value", "其中之一")
    raw = cfxd()
    raw["records"]["shift"]["rows"][0]["required"] = "提醒"
    assert_error(raw, "records.shift.rows[0].required", "錯誤 / 警告")
    raw = cfxd()
    raw["records"]["issue"]["fields"][1]["key"] = "received_by"
    assert_error(raw, "records.issue.fields", "重複")


def test_record_keys_checked_against_models():
    raw = cfxd()
    raw["records"]["issue"]["fields"][0]["key"] = "received_on"
    raw["report"]["copy_fields"].append("no_such_column")
    p, errs = schema.build(raw)
    assert errs == []  # 解析時不檢查；app 啟動時（select）才對照資料表
    found = dict(schema.model_errors(p))
    assert "IssueRecord" in found["records.issue.fields[0].key"]
    assert "report.copy_fields[6]" in found
    with pytest.raises(ProfileError, match="records.issue.fields\\[0\\].key"):
        profile.select({"TESTING": True, "DR_PROFILE_OBJ": p}, "test", True)


# ---------------------------------------------------------------- 功能開關


def test_narrative_off_requirements():
    raw = cfxd()
    raw["report"]["narrative"] = False
    errs = dict(errors(raw))
    assert "checks.record_check" in errs
    assert "cover.layout.record_table_top_without_narrative" in errs
    assert "report.default_inspection_summary" in errs and "report.default_onsite_summary" in errs


def test_alarm_counts_off_requirements():
    raw = cfxd()
    raw["report"]["alarm_counts"] = False
    errs = dict(errors(raw))
    for k in ("cover.alarm_count_lines", "checks.alarm_total_rule", "cover.layout.true_alarm_table_top_without_counts",
              "report.copy_fields"):
        assert k in errs, (k, errs)


def test_inspection_time_default_must_parse():
    raw = cfxd()
    raw["report"]["default_inspection_time"] = "ten o'clock"
    assert_error(raw, "report.default_inspection_time", "無法")


# ---------------------------------------------------------------- 封面


@pytest.mark.parametrize("key,n", [("tables", 3), ("headings", 5), ("outline", 6), ("revision_heads", 5),
                                   ("reports_control_heads", 3)])
def test_cover_lengths(key, n):
    raw = cfxd()
    raw["cover"][key] = (raw["cover"][key] * 2)[:n]
    assert_error(raw, f"cover.{key}", "必須有")


def test_cover_contents_and_identity_rows():
    raw = cfxd()
    raw["cover"]["contents"] = raw["cover"]["contents"][:5]
    assert_error(raw, "cover.contents", "6～6")
    raw = cfxd()
    c = raw["cover"]["contents"]
    c[2], c[3] = c[3], c[2]
    assert_error(raw, "cover.contents", "依序")
    raw = cfxd()
    raw["cover"]["identity_rows"] = []
    assert_error(raw, "cover.identity_rows", "1～10")
    raw = cfxd()
    raw["cover"]["identity_rows"] = raw["cover"]["identity_rows"] * 2
    assert_error(raw, "cover.identity_rows", "1～10")


# ---------------------------------------------------------------- 佔位字白名單


@pytest.mark.parametrize("path,value,msg", [
    ("cover.header_line2", "Daily Work Report{doc}", "不允許的佔位字"),
    ("cover.header_line2", "{doc_no!r}", "轉換"),
    ("cover.header_line2", "{doc_no.upper}", "不是單純的欄位名稱"),
    ("cover.header_line2", "{doc_no[0]}", "不是單純的欄位名稱"),
    ("cover.header_line2", "{}", "不是單純的欄位名稱"),
    ("cover.header_line2", "{0}", "不是單純的欄位名稱"),
    ("cover.header_line2", "{doc_no:{revision}}", "格式規格"),
    ("cover.header_line2", "Report {doc_no", "大括號"),
    ("screenshots.title", "{purpose}", "不允許的佔位字"),
    ("pdf.title", "{doc_no} {date}", "不允許的佔位字"),
    ("pdf.filename", "{doc_no}_{author}.pdf", "不允許的佔位字"),
    ("ai.prompt_subject", "{project_title}", "不允許任何佔位字"),
])
def test_placeholder_whitelist(path, value, msg):
    raw = cfxd()
    a, b = path.split(".")
    raw[a][b] = value
    assert_error(raw, path, msg)


def test_fmt_module():
    assert fmt.check("{doc_no} {month_label_upper} {alarm_new:>3}", "text") == []
    assert fmt.check("{{literal}} {seq:06d}", "seq") == []
    assert fmt.check("{seq}", "plain")
    assert fmt.render("A-{seq:06d}", seq=12) == "A-000012"
    # 使用者資料只當作值：值裡的大括號不會再被展開
    assert fmt.render("{doc_no} x", doc_no="{secret}") == "{secret} x"
    p = profile.load_builtin("cfxd")
    assert p.fmt(p.pdf.title, doc_no="D-1", contractor_doc_no="C") == "D-1 CFXD SLA Daily Work Report"


def test_pdf_filename_rendered_and_checked():
    raw = cfxd()
    raw["pdf"]["filename"] = "{doc_no}/{date}.pdf"
    assert_error(raw, "pdf.filename", "不允許的字元")
    raw = cfxd()
    raw["pdf"]["filename"] = "{doc_no}:{date}.pdf"
    assert_error(raw, "pdf.filename", "不允許的字元")
    raw = cfxd()
    raw["pdf"]["filename"] = "{doc_no}.txt"
    assert_error(raw, "pdf.filename", "結尾 .pdf")


# ---------------------------------------------------------------- 其他鍵


def test_ocr_rules():
    raw = cfxd()
    raw["ocr"]["date_order"] = "YMD"
    assert_error(raw, "ocr.date_order", "MDY / DMY")
    for box in ([0.5, 0.0, 0.4, 0.1], [0.0, 0.0, 1.2, 0.5], [0.0, 0.5, 1.0, 0.5]):
        raw = cfxd()
        raw["ocr"]["regions"][0]["box"] = box
        assert_error(raw, "ocr.regions[0].box", "x0 < x1")
    raw = cfxd()
    raw["ocr"]["regions"][0]["box"] = [0.0, 0.0, 1.0]
    assert_error(raw, "ocr.regions[0].box", "4～4")


def test_checks_rules():
    raw = cfxd()
    raw["checks"]["record_check"] = "auto"
    raw["checks"]["alarm_total_rule"] = "sum"
    raw["checks"]["equivalent_words"] = [["offline"]]
    raw["checks"]["not_launched_re"] = "(unclosed"
    errs = dict(errors(raw))
    assert {"checks.record_check", "checks.alarm_total_rule", "checks.equivalent_words[0]",
            "checks.not_launched_re"} <= set(errs)


def test_settings_defaults_allow_list():
    raw = cfxd()
    raw["settings_defaults"]["login_fail_user"] = "3"  # 登入安全設定不能由設定檔提供
    assert_error(raw, "settings_defaults.login_fail_user", "不能由設定檔提供")
    raw = cfxd()
    raw["settings_defaults"]["warroom_types"] = "alarm"
    assert_error(raw, "settings_defaults.warroom_types", "陣列")


# ---------------------------------------------------------------- 種子資料


def test_seed_rules():
    seeds = copy.deepcopy(CFXD_SEEDS)
    seeds["checklist"][0]["sheet"] = "network"
    seeds["checklist"][1].pop("item_no")
    seeds["checklist"][2]["colour"] = "red"
    seeds["screenshot_sections"][1] = ["1", "dup"]
    seeds["screenshot_sections"][2] = ["A.1", "bad"]
    seeds["screenshot_sections"][3] = ["4"]
    errs = dict(errors(cfxd(), seeds))
    assert "seed/checklist.json[0].sheet" in errs and "network" in errs["seed/checklist.json[0].sheet"]
    assert "item_no" in errs["seed/checklist.json[1]"]
    assert "seed/checklist.json[2].colour" in errs
    sec = [m for p, m in errors(cfxd(), seeds) if p.startswith("seed/screenshot_sections.json")]
    assert any("重複" in m for m in sec) and any("格式不正確" in m for m in sec) and any("[章節編號, 標題]" in m for m in sec)
    seeds = copy.deepcopy(CFXD_SEEDS)
    seeds["checklist"] = {"rows": []}
    assert_error(cfxd(), "seed/checklist.json", "陣列", seeds=seeds)


def test_empty_checklist_seed_allowed(tmp_path):
    d = tmp_path / "prof"
    shutil.copytree(DEMO_DIR, d)
    (d / "seed" / "checklist.json").write_text("[]\n")
    p = profile.load_dir(str(d))
    assert p.seed.checklist_rows == () and len(p.seed.sections) == 5


def test_missing_page_break_codes_only_warn(tmp_path, caplog):
    d = tmp_path / "prof"
    shutil.copytree(DEMO_DIR, d)
    text = (d / "profile.toml").read_text(encoding="utf-8").replace('page_breaks = ["2.1"]', 'page_breaks = ["9.9"]')
    (d / "profile.toml").write_text(text, encoding="utf-8")
    with caplog.at_level("WARNING", logger="app.profile"):
        p = profile.load_dir(str(d))
    assert p.screenshots.page_breaks == ("9.9",) and "9.9" in caplog.text


# ---------------------------------------------------------------- 載入（檔案）


def _copy_demo(tmp_path):
    d = tmp_path / "demo"
    shutil.copytree(DEMO_DIR, d)
    return d


def test_loader_messages(tmp_path):
    with pytest.raises(ProfileError, match=r"^找不到文件格式設定檔 nope（內建：cfxd；外部設定檔請設定 DR_PROFILE_DIR）$"):
        profile.load_builtin("nope")
    d = _copy_demo(tmp_path)
    (d / "seed" / "screenshot_sections.json").unlink()
    with pytest.raises(ProfileError, match=r"^文件格式設定檔 demo 無法讀取：.*screenshot_sections.json："):
        profile.load_dir(str(d))
    d = _copy_demo(tmp_path / "b")
    (d / "profile.toml").write_text("id = \"demo\"\nprofile_format = 1\n[identity\n", encoding="utf-8")
    with pytest.raises(ProfileError, match=r"^文件格式設定檔 demo 格式錯誤：profile.toml："):
        profile.load_dir(str(d))
    d = _copy_demo(tmp_path / "c")
    text = (d / "profile.toml").read_text(encoding="utf-8")
    (d / "profile.toml").write_text(text.replace("profile_format = 1", "profile_format = 2"), encoding="utf-8")
    with pytest.raises(ProfileError, match=r"^文件格式設定檔 demo 的格式版本 2 不支援（本版支援 1）$"):
        profile.load_dir(str(d))
    with pytest.raises(ProfileError, match="與選用的設定檔 other 不同"):
        profile.load_dir(DEMO_DIR, expect_id="other")
    with pytest.raises(ProfileError, match="絕對路徑"):
        profile.load_dir("tests/profiles/demo")


def test_loader_lists_at_most_ten_errors(tmp_path):
    d = _copy_demo(tmp_path)
    text = (d / "profile.toml").read_text(encoding="utf-8")
    text = text.replace("[identity]\n", "[identity]\n" + "".join(f"extra{i} = 1\n" for i in range(13)))
    (d / "profile.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ProfileError) as ei:
        profile.load_dir(str(d))
    msg = str(ei.value)
    assert msg.startswith("文件格式設定檔 demo 格式錯誤：identity.extra0：不認得的設定；")
    assert "identity.extra9" in msg and "identity.extra10" not in msg and msg.endswith("；另有 3 項")
    assert len(ei.value.errors) == 13


def test_seed_path_must_stay_inside(tmp_path):
    d = _copy_demo(tmp_path)
    text = (d / "profile.toml").read_text(encoding="utf-8")
    (d / "profile.toml").write_text(text.replace('checklist = "seed/checklist.json"', 'checklist = "../x.json"'),
                                    encoding="utf-8")
    with pytest.raises(ProfileError, match=r"seed.checklist：必須是設定檔目錄下的 .json 檔"):
        profile.load_dir(str(d))


def test_writable_profile_dir_refused_in_production(tmp_path, monkeypatch):
    d = _copy_demo(tmp_path)
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    with pytest.raises(ProfileError, match=r"^設定檔目錄 .* 可被服務帳號寫入，拒絕載入$"):
        profile.load_dir(str(d), check_perms=True)
    monkeypatch.setattr(os, "access", lambda p, m: False)
    assert profile.load_dir(str(d), check_perms=True).id == "demo"
    monkeypatch.undo()
    assert profile.load_dir(str(d), check_perms=False).id == "demo"  # 開發 / 測試不檢查


def test_sha256_covers_toml_and_seed(tmp_path):
    d = _copy_demo(tmp_path)
    base = profile.load_dir(str(d)).sha256
    assert base == profile.load_dir(DEMO_DIR).sha256  # 與目錄位置無關
    (d / "seed" / "checklist.json").write_text((d / "seed" / "checklist.json").read_text() + " ")
    s2 = profile.load_dir(str(d)).sha256
    (d / "profile.toml").write_text((d / "profile.toml").read_text(encoding="utf-8") + "# x\n", encoding="utf-8")
    s3 = profile.load_dir(str(d)).sha256
    assert len({base, s2, s3}) == 3


# ---------------------------------------------------------------- 型別保留與凍結


def test_numeric_types_preserved():
    p = profile.load_builtin("cfxd")
    onsite_photo = p.records.onsite.fields[5]
    assert onsite_photo.image_height == 260 and type(onsite_photo.image_height) is int
    assert type(onsite_photo.height) is float and onsite_photo.height == 15.15
    shot = p.records.true_alarm.fields[6]
    assert type(shot.image_height) is float and shot.image_height == 395.29
    assert type(p.workbook.alarm_summary.line_height) is float and type(p.workbook.alarm_summary.first_row) is int
    assert type(p.doc_sequence.base_seq) is int and type(p.workbook.docno_scan_rows) is int
    for f in p.records.issue.fields + p.records.system_update.fields:
        assert type(f.height) is float
    raw = cfxd()
    raw["records"]["onsite"]["fields"][5]["image_height"] = 260.0
    q, errs = schema.build(raw)
    assert errs == [] and type(q.records.onsite.fields[5].image_height) is float  # 不轉型：寫什麼就是什麼


def test_profile_is_frozen():
    p = profile.load_builtin("cfxd")
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.id = "x"
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.sheets[0].key = "x"
    assert isinstance(p.sheets, tuple) and isinstance(p.workbook.print_sheets, tuple)
    assert isinstance(p.workbook.alarm_summary.columns, MappingProxyType)
    with pytest.raises(TypeError):
        p.workbook.alarm_summary.columns["note"] = "Z"
    with pytest.raises(TypeError):
        p.seed.checklist_rows[0]["sheet"] = "x"
    assert isinstance(p.settings_defaults["warroom_known_keywords"], tuple)
    assert isinstance(p.checks.not_launched_re, re.Pattern) and p.checks.not_launched_re.flags & re.I


def test_current_outside_app():
    with pytest.raises(RuntimeError, match="^沒有載入文件格式設定檔$"):
        profile.current()


# ---------------------------------------------------------------- 審查修正：檢查不漏出例外、文字範本試產生


@pytest.mark.parametrize("fmt_value", ["DEMO-RP-{seq:s}", "DEMO-{foo}", "DEMO-{0}", "DEMO-{seq[0]}"])
def test_bad_doc_number_format_is_profile_error(tmp_path, fmt_value):
    """文件編號 format 錯誤：列為設定檔錯誤（不讓 ValueError / KeyError 直接拋出，主機指令才不會印出 traceback）。"""
    raw = demo()
    raw["doc_numbers"][0]["format"] = fmt_value
    assert any(p.startswith("doc_numbers[0]") for p, _ in errors(raw, DEMO_SEEDS))
    d = _copy_demo(tmp_path)
    text = (d / "profile.toml").read_text(encoding="utf-8")
    fmt0 = DEMO_RAW["doc_numbers"][0]["format"]
    (d / "profile.toml").write_text(text.replace(f'"{fmt0}"', f'"{fmt_value}"', 1), encoding="utf-8")
    with pytest.raises(ProfileError, match=r"^文件格式設定檔 demo 格式錯誤：doc_numbers\[0\]"):
        profile.load_dir(str(d))


@pytest.mark.parametrize("key,value", [("sheet", ["vm"]), ("order", "1"), ("order", True), ("description", 3),
                                       ("sample_note", None)])
def test_seed_row_types_checked(key, value):
    seeds = copy.deepcopy(DEMO_SEEDS)
    seeds["checklist"][0][key] = value
    assert_error(demo(), f"seed/checklist.json[0].{key}", "必須是", seeds=seeds)


@pytest.mark.parametrize("path,value", [
    ("cover.header_line1", "{author:d}"),
    ("cover.header_line2", "{revision:s}"),
    ("cover.alarm_count_lines", ["New {alarm_new:%Y}"]),
    ("screenshots.title", "{project_title:d}"),
    ("pdf.title", "{doc_no:d}"),
])
def test_text_templates_test_rendered(path, value):
    """白名單內的佔位字，但格式規格不適用實際的值：載入時就是錯誤（不要等到每次產生 PDF 才失敗）。"""
    raw = cfxd()
    a, b = path.split(".")
    raw[a][b] = value
    errs = [(p, m) for p, m in errors(raw) if p.startswith(path)]
    assert errs and all("無法產生" in m for _, m in errs), errs


def test_text_template_specs_that_fit_are_allowed():
    raw = cfxd()
    raw["cover"]["header_line1"] = "Rev {revision:02d} {author:>10} {alarm_new:3d} {month_label_upper}"
    raw["screenshots"]["header_line1"] = "Document No.: {doc_no} Rev {revision}"
    assert errors(raw) == []


def test_unexpected_validator_error_becomes_profile_error(tmp_path, monkeypatch):
    """檢查規則沒有預期到的例外：仍以 ProfileError 回報。"""
    d = _copy_demo(tmp_path)

    def boom(*a, **k):
        raise TypeError("unhashable type: 'list'")

    monkeypatch.setattr(schema, "build", boom)
    with pytest.raises(ProfileError, match=r"^文件格式設定檔 demo 格式錯誤：無法檢查（TypeError：unhashable"):
        profile.load_dir(str(d))


def test_nested_seed_dirs_and_owner_checked(tmp_path, monkeypatch):
    """正式環境：設定檔目錄到種子檔之間的每一層都不能讓服務帳號寫入，也不能屬於服務帳號（擁有者可以 chmod 改回）。"""
    d = _copy_demo(tmp_path)
    (d / "seed" / "sub").mkdir()
    (d / "seed" / "checklist.json").rename(d / "seed" / "sub" / "checklist.json")
    text = (d / "profile.toml").read_text(encoding="utf-8")
    (d / "profile.toml").write_text(text.replace('checklist = "seed/checklist.json"',
                                                 'checklist = "seed/sub/checklist.json"'), encoding="utf-8")
    sub = str(d / "seed" / "sub")
    monkeypatch.setattr(os, "geteuid", lambda: 4242)
    monkeypatch.setattr(os, "access", lambda p, m: str(p) == sub)
    with pytest.raises(ProfileError, match=r"設定檔目錄 .*seed/sub 可被服務帳號寫入"):
        profile.load_dir(str(d), check_perms=True)
    monkeypatch.setattr(os, "access", lambda p, m: False)
    assert profile.load_dir(str(d), check_perms=True).id == "demo"
    real_stat = os.stat
    owned = str(d / "profile.toml")

    class St:
        def __init__(self, st, uid):
            self._st, self.st_uid = st, uid

        def __getattr__(self, k):
            return getattr(self._st, k)

    monkeypatch.setattr(os, "stat", lambda p, *a, **k: St(real_stat(p, *a, **k), 4242 if str(p) == owned else 0))
    with pytest.raises(ProfileError, match=r"profile.toml 可被服務帳號寫入"):
        profile.load_dir(str(d), check_perms=True)


def test_module_check_command(tmp_path, capsys):
    """python -m app.profile check：不啟動網頁程式、不需要資料庫，直接檢查設定檔目錄。"""
    from app.profile.__main__ import main

    assert main(["check", DEMO_DIR]) == 0
    out = capsys.readouterr()
    assert out.out == "demo\n" and "格式正確" in out.err
    assert main(["check", DEMO_DIR, "--id", "other"]) == 1
    assert "與選用的設定檔 other 不同" in capsys.readouterr().err
    d = _copy_demo(tmp_path)
    text = (d / "profile.toml").read_text(encoding="utf-8")
    (d / "profile.toml").write_text(text.replace('header_line1 = "', 'header_line1 = "{author:d}', 1), encoding="utf-8")
    assert main(["check", str(d)]) == 1
    assert "無法產生文字" in capsys.readouterr().err
