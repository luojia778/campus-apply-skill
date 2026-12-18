"""Only synthetic records. The tiny Office/PDF fixtures live in temporary storage."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape
from zipfile import ZipFile

SKILL = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "campus-apply"
sys.path.insert(0, str(SKILL / "scripts"))
import resume


def make_docx(path, lines):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in lines)
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>')


def make_pdf(path, text):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=595, height=842)
    if text:
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
        })
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 30 750 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = content
    writer.write(str(path))


class TestResume(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.example = json.loads((SKILL / "assets/profile.json").read_text(encoding="utf-8"))

    def test_text(self):
        path = self.root / "example.md"
        path.write_text(
            "姓名：演示同学 | 邮箱: demo@example.invalid | 手机：00000000000\n"
            "毕业时间：2027年6月  英语：CET-4\n学校：示例大学\n"
            "## 专业技能\nSQL、Python, SQL\n## 证书\n虚构证书\n"
            "## 实习经历\n2026.07 - 2026.08 示例实验室 | 数据实习生 | 分析模拟数据\n"
            "## 项目经历\n工具 | 开发 | 整理表单\n• 编写测试\n"
            "图表 | 分析 | 模拟数据统计\n## 获奖经历\n虚构奖项\n",
            encoding="utf-8-sig",
        )
        draft = resume.parse(path)
        self.assertFalse(resume.validate(draft))
        self.assertEqual(draft["name"], "演示同学")
        self.assertEqual(draft["graduation_year"], 2027)
        self.assertEqual(draft["phone"], "00000000000")
        self.assertEqual(draft["email"], "demo@example.invalid")
        self.assertEqual(draft["english"], "CET-4")
        self.assertEqual(draft["skills"], ["SQL", "Python"])
        self.assertEqual(draft["certificates"], ["虚构证书"])
        self.assertEqual(draft["education"][0]["school"], "示例大学")
        self.assertEqual(draft["internships"][0]["end"], "2026.08")
        self.assertEqual(len(draft["projects"]), 2)
        self.assertIn("编写测试", draft["projects"][0]["description"])
        self.assertEqual(draft["awards"], ["虚构奖项"])
        self.assertNotIn("confirmed", json.loads(json.dumps(draft)))

    def test_docx(self):
        path = self.root / "example.docx"
        make_docx(path, ["姓名：演示同学", "教育经历", "2023-09 至 2027-06 示例大学 | 信息技术 | 本科"])
        draft = resume.parse(str(path))
        self.assertEqual(draft["major"], "信息技术")
        self.assertEqual(draft["degree"], "本科")
        self.assertEqual(draft["education"][0]["start"], "2023-09")
        self.assertIsNone(draft["graduation_year"])

    def test_split_labels_and_unknown_sections(self):
        path = self.root / "example.docx"
        make_docx(path, ["姓名", "演示同学", "英语：CET-4 其他：样例备注", "教育经历",
                         "示例学校 本科 数据科学", "技能：SQL", "自我评价", "喜欢研究问题"])
        draft = resume.parse(path)
        self.assertEqual(draft["name"], "演示同学")
        self.assertEqual(draft["english"], "CET-4")
        self.assertEqual(draft["degree"], "本科")
        self.assertEqual(draft["major"], "数据科学")
        self.assertEqual(draft["skills"], ["SQL"])

    def test_corrupt_or_unsupported(self):
        for ext in (".docx", ".doc", ".txt"):
            path = self.root / ("broken" + ext)
            path.write_bytes(b"")
            with self.subTest(ext=ext), self.assertRaises(ValueError):
                resume.parse(path)

    def test_blank_or_unrecognized(self):
        blank = json.loads((SKILL / "assets/blank.json").read_text(encoding="utf-8"))
        self.assertTrue(resume.validate(blank))
        path = self.root / "unrecognized.txt"
        path.write_text("这是一段没有字段标签的说明文字。", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "未识别"):
            resume.parse(path)

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "Install pypdf for PDF support")
    def test_pdf(self):
        path = self.root / "example.pdf"
        make_pdf(path, "Name: Demo  Degree: Bachelor  Graduation: 2027")
        draft = resume.parse(path)
        self.assertEqual(draft["name"], "Demo")
        self.assertEqual(draft["degree"], "Bachelor")
        self.assertEqual(draft["graduation_year"], 2027)
        make_pdf(path, "")
        with self.assertRaises(ValueError):
            resume.parse(path)

    def test_unknowns_and_conflicts(self):
        path = self.root / "example.txt"
        path.write_text("姓名：演示甲\n姓名：演示乙\n教育经历\n"
                        "甲大学|信息技术|本科\n乙大学|数据科学|硕士\n", encoding="utf-8")
        draft = resume.parse(path)
        self.assertEqual(draft["name"], "")
        self.assertEqual(len(draft["education"]), 2)
        self.assertFalse(draft["major"])
        self.assertFalse(draft["degree"])
        self.assertTrue(resume.validate(draft))

    def test_ignore_family_and_reference_contacts(self):
        path = self.root / "synthetic.txt"
        path.write_text("姓名：虚构同学\n家庭信息\n姓名：家人样例\n邮箱：other@example.invalid\n"
                        "教育经历\n示例学校 | 本科 | 软件工程\n"
                        "推荐人\n邮箱：referee@example.invalid\n电话：00000\n", encoding="utf-8")
        data = resume.parse(path)
        self.assertEqual(data["name"], "虚构同学")
        self.assertEqual(data["major"], "软件工程")
        self.assertFalse(data["email"] or data["phone"])

    def test_third_party_fields_same_line_and_multiline(self):
        path = self.root / "contacts.docx"
        for role in ("紧急联系人", "紧急联络人", "联系人", "家属", "证明人", "推荐人",
                     "监护人", "Emergency contact", "Referee"):
            for body in ([role + "姓名：示例他人 手机：00000 邮箱：other@example.invalid"],
                         [role, "姓名", "示例他人", "联系方式", "手机：00000", "邮箱：other@example.invalid"]):
                with self.subTest(role=role, lines=len(body)):
                    make_docx(path, ["姓名：虚构同学", *body, "教育经历", "虚构学校 | 本科 | 数学"])
                    draft = resume.parse(path)
                    self.assertEqual(draft["name"], "虚构同学")
                    self.assertFalse(draft["phone"] or draft["email"])
                    self.assertEqual(draft["degree"], "本科")
                    self.assertNotIn("示例他人", json.dumps(draft, ensure_ascii=False))

    def test_both_contact_orders_and_owner_reset(self):
        path = self.root / "mixed.txt"
        other = "紧急联系人姓名：虚构亲友 | 与本人关系：亲属 | 电话：00000 邮箱：other@example.invalid"
        own = "本人姓名：虚构同学 本人手机：11111 邮箱：self@example.invalid"
        for separator in ("\n", " | "):
            for lines in ((own, other), (other, own)):
                with self.subTest(separator=separator, lines=lines):
                    path.write_text(separator.join(lines), encoding="utf-8")
                    draft = resume.parse(path)
                    self.assertEqual((draft["name"], draft["phone"], draft["email"]),
                                     ("虚构同学", "11111", "self@example.invalid"))
        path.write_text("姓名：虚构同学\n推荐人\nother@example.invalid\n个人信息\nself@example.invalid",
                        encoding="utf-8")
        self.assertEqual(resume.parse(path)["email"], "self@example.invalid")
        path.write_text("姓名：虚构同学\n邮箱：other@example.invalid（家属）\n电话：00000", encoding="utf-8")
        draft = resume.parse(path)
        self.assertFalse(draft["phone"] or draft["email"])

    def test_nested_generic_headings_do_not_release_third_party_contact(self):
        path = self.root / "sections.txt"
        for title in ("辅导员联系方式", "导师", "紧急联系人", "班主任", "Academic advisor", "Counsellor"):
            raw = f"姓名：示例同学\n{title}\n基本信息\n联系方式\n手机：12345\n邮箱：other@example.invalid"
            path.write_text(raw, encoding="utf-8")
            other = resume.parse(path)
            self.assertFalse(other["email"] or other["phone"], title)
            path.write_text(raw + "\n本人联系方式\n手机：00000\n邮箱：self@example.invalid", encoding="utf-8")
            own = resume.parse(path)
            self.assertEqual((own["phone"], own["email"]), ("00000", "self@example.invalid"))

    def test_normalized_gpa_labels_filtered_without_changing_fact_store(self):
        for label in ("ＧＰＡ", "Ｇ ｐ Ａ", "g.P.a", "绩 点", "Grade Point Average", "g\u200bpA"):
            fact = label+"：3.77"
            data = dict(education=[dict(school="示例大学", degree="本科", description=fact)],
                        projects=[dict(name="数据报表", description=fact)], skills=["SQL", fact])
            self.assertIn("3.77", resume.tailor(data, {}))
            private = dict(data, display=dict(show_gpa=False))
            self.assertNotIn("3.77", resume.tailor(private, {}))
            self.assertEqual(private["education"][0]["description"], fact)

    def test_form_owner_labels(self):
        for text in ("紧 急 联 系 人", "emergencyContactName", "referee_phone", "parent.email",
                     "familyMemberPhone", "推荐人姓名", "guardian-phone", "证明人联系方式"):
            self.assertTrue(resume.third_party(text), text)
        for text in ("本人姓名", "个人邮箱", "姓名", "personalPhone", "preferences", "email"):
            self.assertFalse(resume.third_party(text), text)

    def test_display_does_not_change_stored_facts(self):
        profile = dict(name="虚构同学", degree="硕士", gpa="3.7",
                       education=[dict(school="甲校", degree="大专", gpa="3.4"),
                                  dict(school="乙校", degree="本科", description="绩点 3.5"),
                                  dict(school="丙校", degree="硕士", gpa="3.7")],
                       awards=["示例奖", "GPA 3.7"])
        self.assertIn("甲校", resume.tailor(profile, {}))
        self.assertIn("GPA 3.7", resume.tailor(profile, {}))
        profile["display"] = dict(show_associate=False, show_gpa=False)
        stored = json.dumps(profile)
        view = resume.display_profile(profile)
        self.assertFalse(view["gpa"])
        self.assertEqual(view, resume.display_profile(view))
        text = resume.tailor(profile, {})
        for hidden in ("甲校", "绩点", "3.4", "3.5", "3.7", "GPA"):
            self.assertNotIn(hidden, text)
        for visible in ("乙校", "丙校", "示例奖"):
            self.assertIn(visible, text)
        self.assertEqual(json.dumps(profile), stored)
        profile["display"]["education"] = "highest"
        self.assertEqual(resume.display_profile(profile)["education"], [{"school": "丙校", "degree": "硕士"}])
        self.assertNotIn("乙校", resume.tailor(profile, {}))
        profile["education"].append({"school": "无法判定层次的学校"})
        with self.assertRaisesRegex(ValueError, "核对"):
            resume.tailor(profile, {})

    def test_associate_fallback_and_display_validation(self):
        record = dict(name="虚构同学", degree="专科", major="示例专业", skills=["SQL"],
                      display={"show_associate": False})
        self.assertEqual(resume.tailor(record, {}), "技能｜SQL")
        self.assertFalse(resume.validate(record))
        for display in (None, {"show_gpa": "false"}, {"show_associate": 0}, {"education": "all-but-one"},
                        {"unknown": True}):
            self.assertTrue(resume.validate(dict(record, display=display)))

    def test_bad_fields(self):
        self.assertFalse(resume.validate(self.example))
        for patch in (
            {"name": ""}, {"email": "invalid"}, {"phone": {}}, {"graduation_year": True},
            {"projects": ["unsupported"]}, {"preferences": {"max_choices": False}},
            {"preferences": {"salary": -1}}, {"preferences": {"travel": 1}},
            {"skills": [False]}, {"authorization": True}, {"preferences": {"exclude": "X"}},
        ):
            with self.subTest(patch=patch):
                self.assertTrue(resume.validate({**self.example, **patch}))

    def test_extract_only(self):
        profile = self.example
        profile["education"].append({"school": "第二示例学校"})
        result = resume.tailor(profile, {"title": "前端开发", "jd": "JavaScript，需博士和十年经验"})
        self.assertIn(profile["projects"][1]["name"], result.splitlines()[0])
        self.assertIn(profile["projects"][0]["description"], result)
        self.assertIn("第二示例学校", result)
        self.assertNotIn("博士", result)
        self.assertNotIn("十年", result)
        self.assertNotIn(profile["phone"], result)
        short = resume.tailor(profile, {"title": "数据分析", "jd": "SQL"}, 55)
        self.assertIn(profile["projects"][0]["name"], short)
        self.assertLessEqual(len(short.encode("utf-16-le")) // 2, 55)

    def test_no_partial_claims(self):
        profile = {"skills": ["示例🎨"]}
        self.assertEqual(resume.tailor(profile, {}, 7), "技能｜示例🎨")
        with self.assertRaises(ValueError):
            resume.tailor(profile, {}, 6)
        with self.assertRaises(ValueError):
            resume.tailor(self.example, {}, 0)


if __name__ == "__main__":
    unittest.main()
