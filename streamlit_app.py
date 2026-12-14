import html
import io
import ipaddress
import json
import re
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
import streamlit as st
import streamlit.components.v1 as components
from language_explorer import render_language_explorer
from linguistic_intelligence_lab import render_linguistic_intelligence_lab
from comparative_linguistics_atlas import render_comparative_linguistics_atlas
from historical_linguistic_evidence_lab import render_historical_evidence_lab

MODEL = "gemini-3.8-flash"
API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def _pdf_inline_markup(text: str) -> str:
    """Convert a small safe subset of Markdown to ReportLab paragraph markup."""
    value = html.escape(str(text), quote=False)
    value = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
        lambda m: f'<link href="{html.escape(m.group(2), quote=True)}" color="#355c7e">{m.group(1)}</link>',
        value,
    )
    value = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", value)
    value = re.sub(r"`([^`]+)`", r"<font name=" + '"Courier"' + r">\1</font>", value)
    return value


def _pdf_markdown_flowables(text: str, styles: dict) -> list:
    from reportlab.platypus import Paragraph, Spacer

    flowables = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            flowables.append(Spacer(1, 5))
        elif line.startswith("#### "):
            flowables.append(Paragraph(_pdf_inline_markup(line[5:]), styles["h3"]))
        elif line.startswith("### "):
            flowables.append(Paragraph(_pdf_inline_markup(line[4:]), styles["h2"]))
        elif line.startswith("## "):
            flowables.append(Paragraph(_pdf_inline_markup(line[3:]), styles["h1"]))
        elif line.startswith("# "):
            flowables.append(Paragraph(_pdf_inline_markup(line[2:]), styles["h1"]))
        elif line.startswith(">"):
            flowables.append(Paragraph(_pdf_inline_markup(line.lstrip("> ")), styles["quote"]))
        elif re.match(r"^[-*•]\s+", line):
            flowables.append(Paragraph("• " + _pdf_inline_markup(re.sub(r"^[-*•]\s+", "", line)), styles["body"]))
        elif re.match(r"^\d+[.)]\s+", line):
            flowables.append(Paragraph(_pdf_inline_markup(line), styles["body"]))
        else:
            flowables.append(Paragraph(_pdf_inline_markup(line), styles["body"]))
    return flowables


def build_research_pdf(title: str, word: str, language: str, mode: str, sections: list, sources: list) -> bytes:
    """Build a readable Bengali/English PDF from the currently displayed research result."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, KeepTogether

    buffer = io.BytesIO()
    font_name = "Helvetica"
    font_stream = None
    if language == "Bengali":
        font_urls = [
            "https://cdn.jsdelivr.net/gh/notofonts/notofonts.github.io/fonts/NotoSansBengali/unhinted/ttf/NotoSansBengali-Regular.ttf",
            "https://raw.githubusercontent.com/notofonts/noto-fonts/main/hinted/ttf/NotoSansBengali/NotoSansBengali-Regular.ttf",
        ]
        last_error = None
        for font_url in font_urls:
            try:
                font_response = requests.get(font_url, timeout=(10, 35))
                font_response.raise_for_status()
                if not font_response.content.startswith(b"\x00\x01\x00\x00"):
                    raise RuntimeError("ডাউনলোড করা বাংলা font ফাইলটি সঠিক TTF নয়।")
                font_stream = io.BytesIO(font_response.content)
                pdfmetrics.registerFont(TTFont("NotoSansBengaliPDF", font_stream, shapable=True))
                font_name = "NotoSansBengaliPDF"
                break
            except Exception as exc:
                last_error = exc
        if font_name == "Helvetica":
            raise RuntimeError(
                "বাংলা PDF font ডাউনলোড করা যায়নি। ইন্টারনেট সংযোগ পরীক্ষা করে আবার PDF তৈরি করুন।"
            ) from last_error

    shaping = 1 if language == "Bengali" else 0
    styles = {
        "title": ParagraphStyle("ReportTitle", fontName=font_name, fontSize=22, leading=30, textColor=colors.HexColor("#182c44"), alignment=TA_CENTER, spaceAfter=10, shaping=shaping),
        "subtitle": ParagraphStyle("ReportSubtitle", fontName=font_name, fontSize=10, leading=16, textColor=colors.HexColor("#6b7280"), alignment=TA_CENTER, spaceAfter=18, shaping=shaping),
        "h1": ParagraphStyle("ReportH1", fontName=font_name, fontSize=16, leading=22, textColor=colors.HexColor("#8c3949"), spaceBefore=13, spaceAfter=7, keepWithNext=True, shaping=shaping),
        "h2": ParagraphStyle("ReportH2", fontName=font_name, fontSize=13, leading=19, textColor=colors.HexColor("#182c44"), spaceBefore=10, spaceAfter=5, keepWithNext=True, shaping=shaping),
        "h3": ParagraphStyle("ReportH3", fontName=font_name, fontSize=11, leading=16, textColor=colors.HexColor("#355c7e"), spaceBefore=7, spaceAfter=4, keepWithNext=True, shaping=shaping),
        "body": ParagraphStyle("ReportBody", fontName=font_name, fontSize=9.5, leading=16, textColor=colors.HexColor("#263445"), spaceAfter=5, shaping=shaping, splitLongWords=1),
        "quote": ParagraphStyle("ReportQuote", fontName=font_name, fontSize=10, leading=17, textColor=colors.HexColor("#5b4631"), leftIndent=14, rightIndent=10, borderColor=colors.HexColor("#d7a84b"), borderWidth=1, borderPadding=8, spaceBefore=4, spaceAfter=8, shaping=shaping),
        "small": ParagraphStyle("ReportSmall", fontName=font_name, fontSize=8, leading=12, textColor=colors.HexColor("#6b7280"), spaceAfter=4, shaping=shaping),
    }

    def add_page_number(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#e8e2d7"))
        canvas.line(42, 38, A4[0] - 42, 38)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#7b8188"))
        canvas.drawString(42, 25, "Bangla Word Analysis")
        canvas.drawRightString(A4[0] - 42, 25, f"Page {doc.page}")
        canvas.restoreState()

    story = [
        Spacer(1, 34),
        Paragraph(_pdf_inline_markup(title), styles["title"]),
        Paragraph(_pdf_inline_markup(word), styles["title"]),
        Paragraph(
            _pdf_inline_markup(f"{language} · {mode} · Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"),
            styles["subtitle"],
        ),
    ]
    for heading, content in sections:
        if not content:
            continue
        story.append(Paragraph(_pdf_inline_markup(heading), styles["h1"]))
        story.extend(_pdf_markdown_flowables(content, styles))

    if sources:
        story.append(Paragraph("তথ্যসূত্র ও Search citations" if language == "Bengali" else "Sources and search citations", styles["h1"]))
        for source in sources:
            url = source.get("url", "")
            if urlparse(url).scheme in ("http", "https"):
                label = source.get("title") or urlparse(url).netloc
                story.append(Paragraph(
                    f'• <link href="{html.escape(url, quote=True)}" color="#355c7e">{_pdf_inline_markup(label)}</link>',
                    styles["body"],
                ))
    elif mode == "Quick":
        story.append(Paragraph(
            "এই Quick উত্তর তৈরির সময় বাহ্যিক ওয়েব অনুসন্ধান করা হয়নি।" if language == "Bengali" else "No external web search was used for this Quick response.",
            styles["small"],
        ))

    story.append(Spacer(1, 12))
    story.append(Paragraph(
        "গবেষণা-নোট: Search citation-এর উপস্থিতি নিজে থেকে মূল পাঠ্য, উদ্ধৃতি বা তারিখের স্বাধীন যাচাই প্রমাণ করে না।" if language == "Bengali" else "Research note: a search citation alone does not independently verify the original text, quotation or date.",
        styles["small"],
    ))
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=48, leftMargin=48, topMargin=52, bottomMargin=54,
        title=f"{word} — {title}", author="Bangla Word Analysis",
    )
    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    return buffer.getvalue()


def add_to_research_library(item: dict):
    library = st.session_state.setdefault("research_library", [])
    item = dict(item)
    item.setdefault("saved_at", datetime.now(timezone.utc).isoformat(timespec="minutes"))
    item.setdefault("id", f"{item.get('language','')}-{item.get('kind','')}-{item.get('word','')}-{item['saved_at']}")
    if not any(existing.get("id") == item["id"] for existing in library):
        library.append(item)


def render_research_library():
    library = st.session_state.setdefault("research_library", [])
    with st.expander(f"📚 Research Library — সংরক্ষিত গবেষণা ({len(library)})", expanded=False):
        st.write("এই browser session-এ সংরক্ষিত গবেষণা এখানে থাকবে। স্থায়ীভাবে রাখতে JSON backup ডাউনলোড করুন; পরে সেটি upload করে ফিরিয়ে আনতে পারবেন। কোনো database বা paid storage ব্যবহার করা হয় না।")
        if library:
            backup = json.dumps({"format": "bangla-word-analysis-library-v1", "items": library}, ensure_ascii=False, indent=2).encode("utf-8")
            st.download_button(
                "Library backup ডাউনলোড করুন (JSON)", data=backup,
                file_name="bangla-word-analysis-library-backup.json",
                mime="application/json", key="research_library_backup",
            )
            st.markdown("#### সংরক্ষিত প্রতিবেদন মুছুন")
            st.caption("যে প্রতিবেদনগুলি মুছতে চান, সেগুলি নির্বাচন করুন। একসঙ্গে একাধিক প্রতিবেদনও মুছতে পারবেন।")
            delete_labels = [
                f"{item.get('word','Word')} · {item.get('language','')} · {item.get('kind','Research')} · {item.get('saved_at','')[:16]} · #{index + 1}"
                for index, item in enumerate(library)
            ]
            selected_for_deletion = st.multiselect(
                "মুছে ফেলার জন্য প্রতিবেদন নির্বাচন করুন",
                options=delete_labels,
                key="research_library_delete_selection",
                placeholder="এক বা একাধিক প্রতিবেদন বেছে নিন",
            )
            if selected_for_deletion:
                st.warning(f"{len(selected_for_deletion)}টি প্রতিবেদন মুছে ফেলা হবে। এই কাজটি ফিরিয়ে আনা যাবে না।")
                if st.button(f"নির্বাচিত {len(selected_for_deletion)}টি প্রতিবেদন মুছে ফেলুন", type="primary", key="research_library_delete_selected"):
                    selected_set = set(selected_for_deletion)
                    library[:] = [
                        item for label, item in zip(delete_labels, library)
                        if label not in selected_set
                    ]
                    st.session_state.pop("research_library_selected_pdf", None)
                    st.session_state.pop("research_library_pdf_id", None)
                    st.session_state.pop("research_library_pdf_error", None)
                    st.session_state.pop("research_library_delete_selection", None)
                    st.rerun()
            labels = [
                f"{item.get('word','Word')} · {item.get('language','')} · {item.get('kind','Research')} · {item.get('saved_at','')[:16]} · #{index + 1}"
                for index, item in enumerate(library)
            ]
            selected_label = st.selectbox("সংরক্ষিত প্রতিবেদন বেছে নিন", labels, key="research_library_select")
            selected_index = labels.index(selected_label)
            selected = library[selected_index]
            st.markdown(f"**{selected.get('title') or selected.get('word','Research')}**")
            st.caption(f"{selected.get('language','')} · {selected.get('mode','')} · সংরক্ষিত: {selected.get('saved_at','')}")
            for heading, content in selected.get("sections", []):
                if content:
                    st.markdown(f"#### {heading}")
                    st.markdown(content)
            if selected.get("sources"):
                st.markdown("#### তথ্যসূত্র / Sources")
                for source in selected["sources"]:
                    url = source.get("url", "")
                    if urlparse(url).scheme in ("http", "https"):
                        st.markdown(f"- [{source.get('title') or url}]({url})")
            pdf_key = "research_library_selected_pdf"
            if st.button("এই প্রতিবেদন থেকে PDF তৈরি করুন", key="research_library_make_pdf"):
                with st.spinner("সংরক্ষিত প্রতিবেদন থেকে PDF তৈরি হচ্ছে…"):
                    try:
                        st.session_state[pdf_key] = build_research_pdf(
                            selected.get("title", "Research Report"), selected.get("word", "Word"),
                            selected.get("language", "Bengali"), selected.get("mode", "Deep Research"),
                            selected.get("sections", []), selected.get("sources", []),
                        )
                        st.session_state["research_library_pdf_name"] = selected.get("filename", "research-report.pdf")
                        st.session_state["research_library_pdf_id"] = selected.get("id")
                        st.session_state.pop("research_library_pdf_error", None)
                    except Exception as exc:
                        st.session_state.pop(pdf_key, None)
                        st.session_state["research_library_pdf_error"] = str(exc)
            if st.session_state.get("research_library_pdf_error"):
                st.error(st.session_state["research_library_pdf_error"])
            if st.session_state.get(pdf_key) and st.session_state.get("research_library_pdf_id") == selected.get("id"):
                st.download_button(
                    "সংরক্ষিত PDF ডাউনলোড করুন", data=st.session_state[pdf_key],
                    file_name=st.session_state.get("research_library_pdf_name", "research-report.pdf"),
                    mime="application/pdf", key="research_library_download_pdf",
                )
            if st.button("এই প্রতিবেদন Library থেকে মুছুন", key="research_library_delete"):
                library.pop(selected_index)
                st.session_state.pop(pdf_key, None)
                st.session_state.pop("research_library_pdf_id", None)
                st.session_state.pop("research_library_pdf_error", None)
                st.rerun()
        else:
            st.info("এখনও কোনো গবেষণা সংরক্ষণ করা হয়নি। বিশ্লেষণের পাশে 'Library-তে সংরক্ষণ করুন' চাপুন।")
        uploaded = st.file_uploader("আগের JSON backup ফিরিয়ে আনুন", type=["json"], key="research_library_upload")
        if uploaded is not None:
            if st.button("Backup থেকে গবেষণা ফিরিয়ে আনুন", key="research_library_restore"):
                try:
                    payload = json.loads(uploaded.getvalue().decode("utf-8"))
                    if payload.get("format") != "bangla-word-analysis-library-v1" or not isinstance(payload.get("items"), list):
                        raise ValueError("এটি বাংলা শব্দ বিশ্লেষণের পরিচিত Library backup নয়।")
                    restored = 0
                    for item in payload["items"]:
                        if not isinstance(item, dict) or not isinstance(item.get("sections"), list) or not isinstance(item.get("sources", []), list):
                            continue
                        if not all(isinstance(part, list) and len(part) == 2 and all(isinstance(v, str) for v in part) for part in item["sections"]):
                            continue
                        safe_item = {
                            "id": str(item.get("id") or f"restored-{restored}-{item.get('word','')}"),
                            "kind": str(item.get("kind", "Research")),
                            "word": str(item.get("word", "Word")),
                            "title": str(item.get("title", "Research Report")),
                            "language": str(item.get("language", "Bengali")),
                            "mode": str(item.get("mode", "Deep Research")),
                            "saved_at": str(item.get("saved_at", "")),
                            "filename": str(item.get("filename", "research-report.pdf")),
                            "sections": item["sections"],
                            "sources": [
                                {"title": str(source.get("title", "")), "url": str(source.get("url", ""))}
                                for source in item.get("sources", []) if isinstance(source, dict)
                                and urlparse(str(source.get("url", ""))).scheme in ("http", "https")
                            ],
                        }
                        if not any(existing.get("id") == safe_item["id"] for existing in library):
                            library.append(safe_item)
                            restored += 1
                    st.success(f"{restored}টি গবেষণা Library-তে ফিরিয়ে আনা হয়েছে।")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Backup পড়া যায়নি: {exc}")


def render_pdf_export(button_label: str, pdf_key: str, filename: str, title: str, word: str, language: str, mode: str, sections: list, sources: list):
    if st.button(button_label, key=f"{pdf_key}_make", type="secondary"):
        with st.spinner("PDF report তৈরি হচ্ছে…"):
            try:
                st.session_state[pdf_key] = build_research_pdf(title, word, language, mode, sections, sources)
                st.session_state[pdf_key + "_filename"] = filename
                st.session_state.pop(pdf_key + "_error", None)
            except Exception as exc:
                st.session_state.pop(pdf_key, None)
                st.session_state[pdf_key + "_error"] = str(exc)
    if st.session_state.get(pdf_key + "_error"):
        st.error(st.session_state[pdf_key + "_error"])
    if st.session_state.get(pdf_key):
        st.download_button(
            "PDF ডাউনলোড করুন" if language == "Bengali" else "Download PDF",
            data=st.session_state[pdf_key],
            file_name=st.session_state.get(pdf_key + "_filename", filename),
            mime="application/pdf",
            key=f"{pdf_key}_download",
        )

FIELDS = [
    ("linguistic_profile", "সম্পূর্ণ ভাষাতাত্ত্বিক প্রোফাইল / Complete Linguistic Profile"),
    ("letter_analysis", "বর্ণ বিশ্লেষণ"),
    ("prakriti", "প্রকৃতি / মূল শব্দ"),
    ("prefix", "উপসর্গ"),
    ("suffix", "প্রত্যয়"),
    ("anusarga", "অনুসর্গ"),
    ("formation_analysis", "শব্দগঠন বিশ্লেষণ"),
    ("origin_analysis", "উৎপত্তিগত বিশ্লেষণ"),
    ("comparative_etymology", "বিশ্ব ভাষাপরিবারে শব্দের তুলনামূলক ইতিহাস"),
    ("ancient_language_comparison", "প্রাচীন ভাষা ও লিপিতে শব্দটির তুলনা: PIE, Egyptian ও Sumerian"),
    ("semantic_analysis", "অর্থগত বিশ্লেষণ"),
    ("synonyms", "সমার্থক শব্দ"),
    ("antonyms", "বিপরীতার্থক শব্দ"),
    ("sandhi_analysis", "সন্ধি বিশ্লেষণ"),
    ("part_of_speech", "পদ প্রকরণ"),
    ("syntax_analysis", "পদ / বাক্যে ব্যবহার"),
    ("action_based_meaning", "ক্রিয়া-ভিত্তিক শব্দার্থ"),
    ("letter_based_meaning", "বর্ণ-ভিত্তিক শব্দার্থ"),
    ("historical_semantics", "কালানুক্রমিক অর্থের বিবর্তন / Historical Semantics"),
    ("textual_evidence", "প্রামাণ্য উদ্ধৃতি ও পাঠ্যপ্রমাণ / Textual Evidence"),
    ("bibliography", "তথ্যসূত্র ও গ্রন্থপঞ্জি / Bibliography"),
    ("phonology_orthography", "ধ্বনিতত্ত্ব, IPA ও বানানের বিবর্তন / Phonology & Orthography"),
    ("dialectology_register", "উপভাষা, আঞ্চলিক প্রয়োগ ও Register"),
    ("grammar_morphology", "ব্যাকরণগত বৈশিষ্ট্য ও রূপতত্ত্ব / Grammar & Morphology"),
    ("collocations_idioms", "সহাবস্থান, বাগধারা ও প্রবাদ / Collocations & Idioms"),
    ("evidence_panel", "গবেষণার নির্ভরযোগ্যতা ও প্রমাণ / Research Reliability & Evidence"),
    ("reliability_note", "বিশ্লেষণের সীমা ও নির্ভরযোগ্যতা"),
]

MODE_FIELDS = {
    "Quick": [
        "linguistic_profile", "letter_analysis", "formation_analysis", "semantic_analysis",
        "synonyms", "antonyms", "part_of_speech", "syntax_analysis",
        "reliability_note", "evidence_panel",
    ],
    "Standard": [
        "linguistic_profile", "letter_analysis", "prakriti", "prefix", "suffix", "anusarga",
        "formation_analysis", "origin_analysis",
        "semantic_analysis", "synonyms", "antonyms", "part_of_speech",
        "syntax_analysis", "historical_semantics", "phonology_orthography",
        "grammar_morphology", "collocations_idioms", "evidence_panel", "reliability_note",
    ],
    "Deep Research": [key for key, _ in FIELDS],
}

MODE_DESCRIPTIONS = {
    "Quick": "দ্রুত অভিধান: অর্থ, শব্দগঠন, পদ, সমার্থক ও বিপরীতার্থক শব্দ। বাহ্যিক ওয়েব অনুসন্ধান করা হবে না।",
    "Standard": "মাঝারি গবেষণা: শব্দের উৎস, অর্থের ইতিহাস, IPA, ব্যাকরণ ও তুলনামূলক ব্যুৎপত্তি—প্রাসঙ্গিক ওয়েব সূত্রসহ।",
    "Deep Research": "বিস্তৃত গবেষণা: প্রাচীনতম ব্যবহার, ঐতিহাসিক উদ্ধৃতি, গ্রন্থপঞ্জি, উপভাষা, প্রাচীন ভাষা ও সব বিস্তারিত বিভাগ।",
}

def schema_for_mode(mode: str):
    selected = MODE_FIELDS[mode]
    properties = {
        "word": {"type": "string"},
        "pronunciation": {"type": "string"},
        **{key: {"type": "string"} for key in selected},
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
    }

st.set_page_config(page_title="বাংলা শব্দ বিশ্লেষণ", page_icon="icon.svg", layout="wide")
st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Hind+Siliguri:wght@400;500;600;700&family=Noto+Serif+Bengali:wght@400;500;600;700&display=swap');
      html, body { font-family: 'Hind Siliguri', sans-serif; }
      .stApp, .stApp p, .stApp label, .stApp input, .stApp textarea,
      .stApp button, .stApp [data-testid="stMarkdownContainer"] {
        font-family: 'Hind Siliguri', sans-serif;
      }
      /* Keep Streamlit's icon font intact; otherwise expander icons render as text. */
      .material-symbols-rounded, .material-icons, [data-testid="stIconMaterial"] {
        font-family: 'Material Symbols Rounded' !important;
      }
      .stApp { background: #f7f4ee; color: #1d2e42; }
      .block-container { max-width: 1180px; padding-top: 2rem; padding-bottom: 4rem; }
      h1, h2, h3 { color: #182c44; letter-spacing: 0; }
      .stMarkdown p, .stMarkdown li { line-height: 1.85; font-size: 1.02rem; }
      .stMarkdown li { margin-bottom: .45rem; }
      .stMarkdown h2, .stMarkdown h3, .stMarkdown h4 { margin-top: 1.4rem; margin-bottom: .7rem; }
      .stMarkdown blockquote { background: #f1eee7; border-left: 3px solid #c58b45; padding: .7rem 1rem; border-radius: 0 10px 10px 0; }
      div[data-testid="stExpander"] { border-radius: 12px; border-color: #e8e2d7; }
      div[data-testid="stForm"] { margin-top: .6rem; margin-bottom: .8rem; }
      div[data-testid="stButton"] button, div[data-testid="stFormSubmitButton"] button { min-height: 2.8rem; border-radius: 10px; }
      .hero { text-align:center; padding: 1.2rem 0 .5rem; }
      .eyebrow { color:#8c3949; font-weight:700; letter-spacing:1px; }
      .hero h1 { font-family:'Noto Serif Bengali',serif; }
      .muted { color:#777c80; }
      .donation-card { background:#fffefa; border:1px solid #e8e2d7; border-left:3px solid #d7a84b; border-radius:12px; padding:.75rem .85rem; margin:.5rem 0 .35rem; }
      .donation-card p { color:#777c80; font-size:.9rem; line-height:1.5; margin:.35rem 0 0; }
      div[data-testid="stForm"] { background:#fffefa; border:1px solid #e8e2d7; border-radius:16px; padding:1rem; }
      div[data-testid="stVerticalBlockBorderWrapper"] { background:#fffefa; border-color:#eee8de; }
      a { color:#355c7e !important; }
    </style>
    """,
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="hero"><div class="eyebrow">BILINGUAL LINGUISTIC RESEARCH WORKSPACE · দ্বিভাষিক ভাষা-গবেষণা</div>'
    '<h1>শব্দের গঠন, ইতিহাস ও অর্থের বিবর্তন</h1>'
    '<p class="muted">বাংলা ও English—দুই ভাষার শব্দ নিয়ে অভিধান, ব্যুৎপত্তি, ঐতিহাসিক ব্যবহার, corpus, সাহিত্য, তুলনামূলক ভাষাতত্ত্ব ও গবেষণা-প্রতিবেদন তৈরি করুন।</p>'
    '<p class="muted">Created &amp; Maintained by NilanjanC</p></div>',
    unsafe_allow_html=True,
)
st.markdown("""
<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin:1rem 0 1.2rem">
 <div style="background:#fffefa;border:1px solid #d8cdbd;border-top:4px solid #8c3949;border-radius:14px;padding:18px">
  <div style="font-size:1.35rem;font-weight:700;color:#182c44">বাংলা শব্দ বিশ্লেষণ</div>
  <div style="font-size:.95rem;color:#5f6872;margin:.3rem 0 .7rem">Bengali Word Research</div>
  <div style="color:#39495a;line-height:1.7">শব্দগঠন · ব্যুৎপত্তি · অর্থ · উপভাষা · ঐতিহাসিক পাঠ · সাহিত্যিক ব্যবহার · প্রমাণ ও গ্রন্থপঞ্জি</div>
  <div style="margin-top:.7rem;font-weight:600;color:#8c3949">বাংলা শব্দ লিখুন নিচের প্রথম অনুসন্ধান বাক্সে ↓</div>
 </div>
 <div style="background:#fffefa;border:1px solid #d8cdbd;border-top:4px solid #355c7e;border-radius:14px;padding:18px">
  <div style="font-size:1.35rem;font-weight:700;color:#182c44">English Word Analysis</div>
  <div style="font-size:.95rem;color:#5f6872;margin:.3rem 0 .7rem">English Dictionary &amp; Etymology Research</div>
  <div style="color:#39495a;line-height:1.7">Meaning · Word formation · Etymology · PIE roots · Historical texts · Semantic change · Literature · Comparative linguistics</div>
  <div style="margin-top:.7rem;font-weight:600;color:#355c7e">Enter an English word in the English research panel below ↓</div>
 </div>
</div>
<div style="background:#f0eee8;border-radius:12px;padding:14px 18px;margin-bottom:1rem;color:#39495a">
 <strong>One word opens many research paths / একটি শব্দ থেকে বহু গবেষণার পথ</strong><br>
 Quick dictionary analysis · Standard source-based research · Deep Research · Corpus &amp; frequency · Historical timeline · Semantic evolution · Literature &amp; culture · Word networks · Multilingual comparison · Hypothesis notebook · Academic PDF reports.
</div>
""", unsafe_allow_html=True)

@st.dialog("অনুদান করুন", width="large")
def donation_dialog() -> None:
    st.write("আপনার অনুদান বাংলা শব্দ বিশ্লেষণ টুলটির রক্ষণাবেক্ষণ ও উন্নতিতে সাহায্য করবে।")
    components.html(
        '<form><script src="https://checkout.razorpay.com/v1/payment-button.js" '
        'data-payment_button_id="pl_Tvez6NOZsFJFmN" async></script></form>',
        height=620,
        scrolling=True,
    )


with st.sidebar:
    st.markdown(
        '<div class="donation-card"><strong>💛 বাংলা ভাষার পাশে</strong>'
        '<p>টুলটি কাজে লাগলে, ছোট অনুদানে এর রক্ষণাবেক্ষণ ও উন্নতিতে সহায়তা করুন।</p></div>',
        unsafe_allow_html=True,
    )
    if st.button("অনুদান করুন", key="donate", use_container_width=True):
        donation_dialog()


render_research_library()


def build_prompt(word: str, language: str = "Bengali", mode: str = "Standard") -> str:
    language_name = "বাংলা" if language == "Bengali" else "ইংরেজি"
    source_guidance = "বাংলা অভিধান ও দক্ষিণ এশীয় ভাষাতাত্ত্বিক সূত্র" if language == "Bengali" else "বিশ্বস্ত ইংরেজি etymological dictionaries, historical corpora, specialist dictionaries এবং peer-reviewed linguistic sources"
    research_instruction = {
        "Quick": "কোনো Google Search বা বাহ্যিক ওয়েব অনুসন্ধান করবেন না। প্রচলিত ও নির্ভরযোগ্য ভাষাগত জ্ঞান থেকে সংক্ষিপ্ত অভিধান-উত্তর দিন; অনিশ্চিত ঐতিহাসিক দাবি করবেন না।",
        "Standard": f"শুধু শব্দটির উৎস, প্রধান অর্থ, উচ্চারণ ও ব্যাকরণের জন্য প্রাসঙ্গিক ২-৪টি নির্ভরযোগ্য {source_guidance} অনুসন্ধান করুন। অপ্রাসঙ্গিক ভাষাপরিবার বা উৎস খুঁজবেন না।",
        "Deep Research": f"Google Search ব্যবহার করে একাধিক নির্ভরযোগ্য {source_guidance}, ঐতিহাসিক অভিধান, corpus ও গবেষণা-উৎস যাচাই করুন। প্রতিটি ঐতিহাসিক দাবির পক্ষে প্রমাণ খুঁজুন।",
    }[mode]
    evidence_instruction = {
        "Quick": "evidence_panel-এ ২-৩টি ছোট bullet দিন: এটি ওয়েব-যাচাইবিহীন প্রাথমিক উত্তর; কোন অংশ সাধারণ ভাষাজ্ঞানভিত্তিক; কী অনিশ্চিত বা যাচাই হয়নি। কোনো উৎস বা citation consulted হয়েছে বলে দাবি করবেন না।",
        "Standard": "evidence_panel-এ প্রতিটি প্রধান দাবির জন্য আলাদা Markdown bullet দিন: দাবি — Confidence: Established/Probable/Debated/Unverified — Source: পূর্ণ URL। URL অবশ্যই Google Search grounding citation-এ পাওয়া হুবহু URL হতে হবে; URL বানাবেন না। citation URL না থাকলে No directly matched source লিখুন। একটি সাধারণ search result-কে সব দাবির প্রমাণ বলবেন না.",
        "Deep Research": "evidence_panel-এ Markdown শিরোনাম ও bullet ব্যবহার করুন: Claim-by-claim evidence, Confidence, Contradictory evidence, Missing evidence / unresolved questions। প্রতিটি দাবির পাশে Google Search grounding citation-এ পাওয়া হুবহু পূর্ণ URL দিন; URL না থাকলে No directly matched source লিখুন। URL বা bibliography entry বানাবেন না। মূল লিপি, diacritic ও scholarly transliteration উৎস থেকে হুবহু যাচাই ছাড়া লিখবেন না; অনিশ্চিত পাঠকে [uncertain reading] বলুন। কোনো উদ্ধৃতি, সাল, পৃষ্ঠা বা proto-form বানাবেন না। শুধু বাস্তবে দেখা উৎসকেই consulted বলুন.",
    }[mode]
    mode_scope = {
        "Quick": "শুধু Quick mode-এর schema-তে থাকা ঘরগুলো সংক্ষেপে পূরণ করুন।",
        "Standard": "Standard mode-এর ঘরগুলোতে মাঝারি গভীরতার, সূত্র-সমর্থিত উত্তর দিন; প্রমাণ না থাকলে অনিশ্চয়তা জানান।",
        "Deep Research": "Deep Research mode-এর প্রতিটি ঘরে বিস্তারিত, সূত্র-সমর্থিত উত্তর দিন।",
    }[mode]
    return f"""“{word}” {language_name} শব্দটির একটি স্বতন্ত্র ভাষাতাত্ত্বিক বিশ্লেষণ তৈরি করুন। {research_instruction} সব ব্যাখ্যা সহজ বাংলায় লিখুন। {mode_scope} {evidence_instruction} JSON schema-র প্রতিটি ঘর পূরণ করুন।
বিশ্লেষণের নিয়ম:
- প্রাচীন/প্রাকৃত/সংস্কৃত লিপির রূপ বা transliteration নির্ভরযোগ্য অভিধান/edition-এ হুবহু যাচাই ছাড়া লিখবেন না। বাংলা “আলো”-র ক্ষেত্রে উৎসে সমর্থিত হলে Sanskrit आलोक (āloka) → Prakrit 𑀆𑀮𑁄𑀅 (āloa) → Bengali আলো (ālo) পথটি উদাহরণ হিসেবে উল্লেখ করা যেতে পারে; “আলোচ” বা অন্য অযাচাইকৃত রূপ লিখবেন না। এই উদাহরণ অন্য শব্দে সাধারণীকরণ করবেন না।
- প্রত্যেক confidence label কেবল তার ঠিক আগের দাবিটির জন্য প্রযোজ্য হবে; এক label দিয়ে একাধিক ভিন্ন দাবিকে একই মাত্রায় নিশ্চিত দেখাবেন না।
- linguistic_profile-এ একটি সংক্ষিপ্ত, সুনির্দিষ্ট structured profile দিন: (১) standard pronunciation ও IPA, (২) syllable division, (৩) part of speech ও প্রাসঙ্গিক grammatical category, (৪) প্রযোজ্য inflectional forms/paradigm, (৫) word-formation type—যেমন simple, derived, compound, inflected বা borrowed, (৬) register/usage labels—যেমন formal, colloquial, literary, archaic, regional, technical। Bengali-তে সাধু/চলিত ও প্রাসঙ্গিক আঞ্চলিক রূপ আলাদা করুন; English-এ প্রাসঙ্গিক হলে British/American pronunciation বা spelling variant দিন। কোনো বৈশিষ্ট্য ভাষাটিতে প্রযোজ্য না হলে “প্রযোজ্য নয়” বলুন; নির্ভরযোগ্য তথ্য না থাকলে “যাচাই প্রয়োজন” লিখুন। IPA, syllable division, dialect label বা inflection অনুমান করে নিশ্চিত তথ্য হিসেবে লিখবেন না।
- প্রকৃতি/মূল শব্দ, উপসর্গ, প্রত্যয়, অনুসর্গ, শব্দগঠন এবং সন্ধি—প্রতিটি আলাদা করে বিচার করুন। কোনোটি প্রযোজ্য না হলে “প্রযোজ্য নয়” বলুন; কল্পিত উপাদান বানাবেন না।
- উৎপত্তিগত বিশ্লেষণে উৎসভাষা বা ঐতিহাসিক পরিবর্তনের দাবির পাশে নির্ভরযোগ্য সূত্রের ভিত্তি দিন; নিশ্চিত না হলে অনিশ্চয়তা স্পষ্ট করুন।
- তুলনামূলক ব্যুৎপত্তি (comparative_etymology) অংশে Bengali শব্দটির সম্ভাব্য ইতিহাসকে বিশ্ব ভাষাপরিবারের প্রেক্ষিতে অনুসন্ধান করুন। অন্তর্ভুক্তির ক্ষেত্র: Indo-European/PIE, Austroasiatic (Munda/Kol সহ), Dravidian, Afro-Asiatic (Semitic, Egyptian, Berber, Cushitic, Chadic, Omotic), Turkic, Sino-Tibetan, Japonic, Austronesian (Malayic সহ), Australian language families, Niger-Congo এবং অন্যান্য প্রাসঙ্গিক পরিবার। সব পরিবারের জন্য জোর করে শব্দ দেবেন না; প্রমাণ না থাকলে তা স্পষ্টভাবে লিখুন।
- প্রতিটি তুলনাকে অবশ্যই শ্রেণিবদ্ধ করুন: inherited cognate (একই পূর্বপুরুষ থেকে উত্তরাধিকার), loanword (ঋণশব্দ; সম্ভব হলে ধারদাতা/গ্রহীতা ও সময়), contact influence, semantic parallel (শুধু অর্থের মিল), debated hypothesis, অথবা no established relationship।
- ধ্বনিগত সাদৃশ্য একা cognacy-র প্রমাণ নয়। নিয়মিত sound correspondence, ঐতিহাসিক স্তর, রূপতত্ত্ব ও নির্ভরযোগ্য প্রকাশিত সূত্র ছাড়া কোনো proto-root দাবি করবেন না।
- Proto-Austric বা অন্যান্য দূরবর্তী/বিতর্কিত macro-family প্রস্তাব থাকলে কেবল hypothesis হিসেবে উপস্থাপন করুন; প্রতিষ্ঠিত family বলে লিখবেন না। “Austric” কোনো প্রতিষ্ঠিত একক পরিবার নয়।
- যেখানে সমর্থিত, প্রত্যেক root-এর proto-stage, reconstructed form (asterisk-সহ), মূল অর্থ, ধ্বনি-বিবর্তন, সংশ্লিষ্ট ভাষার attested word, transliteration/IPA, semantic change ও সূত্র দিন। আলাদা করুন immediate donor বনাম ultimate ancestry।
- confidence label ব্যবহার করুন: established, probable, disputed, speculative, no evidence found। বিরোধী scholarly analysis থাকলে তা সংক্ষেপে দেখান।
- ancient_language_comparison অংশে এই নির্দিষ্ট শব্দটির PIE, Ancient Egyptian এবং Sumerian-এ কোনো attested বা reconstructed সমতুল্য আছে কি না যাচাই করুন। PIE-র ক্ষেত্রে reconstructed root ও প্রকৃত gloss দিন। Ancient Egyptian-এর ক্ষেত্রে hieroglyphic/হায়ারাটিক/ডেমোটিক বানান ও scholarly transliteration কেবল বিশেষজ্ঞ সূত্রে সমর্থিত হলে দিন। Sumerian-এর ক্ষেত্রে cuneiform sign sequence, scholarly transliteration ও শব্দের অর্থ আলাদা করে দিন। সমতুল্য না থাকলে স্পষ্টভাবে “প্রমাণিত সমতুল্য পাওয়া যায়নি” বলুন।
- PIE, Ancient Egyptian এবং Sumerian আলাদা ভাষা-ঐতিহ্য। Sumerian একটি language isolate; Egyptian Afro-Asiatic-এর শাখা; PIE একটি reconstructed ancestor। এদের লিপির চিহ্নকে “একই alphabet-এর অর্থ” বা শব্দের গোপন অর্থ হিসেবে দেখাবেন না। Hieroglyphs ও cuneiform-এ logographic/phonetic চিহ্ন থাকতে পারে; চিহ্নের ধ্বনি/শব্দমূল্য এবং সম্পূর্ণ শব্দের অর্থ গুলিয়ে ফেলবেন না। কেবল exact lexical comparison এবং প্রমাণিত ইতিহাস দিন।

- historical_semantics অংশে শব্দটির অর্থের কালানুক্রমিক বিবর্তন দিন: প্রতিটি পর্যায়ে সময়/শতক বা নির্দিষ্ট তারিখ, তৎকালীন অর্থ, বর্তমান অর্থের সঙ্গে পার্থক্য এবং semantic change-এর ধরন (অর্থপ্রসারণ, অর্থসংকোচন, উন্নতি, অবনতি, রূপকায়ন, metonymy ইত্যাদি) উল্লেখ করুন। প্রতিটি পর্যায়ের দাবি সূত্রে সমর্থিত হতে হবে।
- প্রথম লিখিত ব্যবহার/প্রথম নথিভুক্ত ব্যবহার (earliest known attestation) আলাদা করে দিন: সুনির্দিষ্ট সাল জানা থাকলে সাল, না হলে সতর্কভাবে আনুমানিক সময়/শতক; নথি/সাহিত্য/শিলালিপি/পুঁথির নাম, লেখক (জানা থাকলে), ভাষার ঐতিহাসিক স্তর, ব্যবহারের প্রেক্ষাপট এবং প্রমাণের সূত্র দিন। “প্রথম ব্যবহার” নয়, “এখন পর্যন্ত পাওয়া প্রাচীনতম নথিভুক্ত ব্যবহার” লিখুন; নতুন প্রমাণে তারিখ বদলাতে পারে।
- textual_evidence-এ প্রাচীন, মধ্যযুগীয় ও আধুনিক—যে সময়পর্বে প্রমাণ সত্যিই পাওয়া যায়—প্রতিটি পৃথক অর্থের পক্ষে সংক্ষিপ্ত, হুবহু যাচাইকৃত উদ্ধৃতি দিন। উদ্ধৃতির মূল ভাষা/লিপি, প্রয়োজনে transliteration, সহজ অর্থ/অনুবাদ, লেখক, রচনা, রচনার আনুমানিক তারিখ এবং নির্দিষ্ট পৃষ্ঠা/অধ্যায়/শ্লোক/লাইন/নথি নম্বর দিন। মূল পাঠ যাচাই করা না গেলে উদ্ধৃতি বানাবেন না; paraphrase হলে স্পষ্টভাবে paraphrase বলুন। কপিরাইট-সুরক্ষিত আধুনিক উৎস থেকে উদ্ধৃতি সংক্ষিপ্ত রাখুন (প্রতি উৎসে সর্বোচ্চ ২৫ শব্দ)।
- bibliography-তে ব্যবহৃত অভিধান, corpus, critical edition, শিলালিপি-সংকলন ও গবেষণাপত্রের লেখক/সম্পাদক, পূর্ণ শিরোনাম, সংস্করণ, প্রকাশক, প্রকাশ-সাল, প্রাসঙ্গিক পৃষ্ঠা/entry/URL/DOI দিন—শুধু যাচাইযোগ্য তথ্য থাকলে। পৃষ্ঠা নম্বর অনুমান করবেন না; অনলাইন সংস্করণে পৃষ্ঠা না থাকলে entry/section/line বা URL দিন। Search citation এবং পূর্ণ গ্রন্থপঞ্জি আলাদা করে চিহ্নিত করুন।
- phonology_orthography-তে IPA-তে প্রমিত উচ্চারণ, প্রয়োজনমতো syllable stress/tone, এবং নথিভুক্ত আঞ্চলিক/ঐতিহাসিক উচ্চারণ দিন; IPA অনিশ্চিত হলে তা বলুন। প্রাচীন থেকে আধুনিক বানানের উল্লেখযোগ্য variant spelling, সময়কাল, লিপি/লেখ্যরীতি ও সূত্র তালিকাভুক্ত করুন। বাংলা শব্দে প্রাসঙ্গিক হলে সাধু/চলিত বা আঞ্চলিক উচ্চারণের পার্থক্য দিন; ইংরেজিতে British/American ও ঐতিহাসিক উচ্চারণের পার্থক্য দিন।
- dialectology_register-এ নির্দিষ্ট অঞ্চল/উপভাষার নামসহ অর্থ বা উচ্চারণের পার্থক্য দিন; অঞ্চল নির্দিষ্ট করা না গেলে অনুমান করবেন না। শব্দটি সাধু, চলিত, কথ্য, লৌকিক, আঞ্চলিক, অপ্রচলিত/archaic, আনুষ্ঠানিক, অপভাষা বা কোনো বিশেষ শাস্ত্রের technical term কি না—প্রমাণসহ চিহ্নিত করুন।
- grammar_morphology-তে শব্দশ্রেণি, গণনীয়/অগণনীয়তা, লিঙ্গ/বচন/কারক বা বিভক্তি, প্রত্যয়/রূপগঠন, এবং ক্রিয়া হলে প্রাসঙ্গিক কাল-পুরুষ-রূপের paradigm দিন। বাংলা ও ইংরেজির ব্যাকরণ এক নিয়মে ফেলবেন না; যে বৈশিষ্ট্য ভাষাটিতে প্রযোজ্য নয়, তা স্পষ্ট করে “প্রযোজ্য নয়” বলুন। অনিয়মিত রূপ ও ব্যতিক্রম আলাদা করুন।
- collocations_idioms-এ স্বাভাবিক ও corpus/অভিধান-সমর্থিত collocation, fixed expression, idiom, proverb দিন; প্রতিটির অর্থ ও সংক্ষিপ্ত উদাহরণ দিন। আঞ্চলিক/পুরোনো/কম প্রচলিত হলে label দিন; কৃত্রিম শব্দ-জুটি বানাবেন না।
- অর্থগত বিশ্লেষণে প্রচলিত অর্থ, প্রসঙ্গভেদ, রূপক অর্থ আলাদা করুন।
- সমার্থক শব্দ (synonyms) ও বিপরীতার্থক শব্দ (antonyms): Bengali mode-এ প্রাসঙ্গিক বাংলা শব্দ দিন। English mode-এ এই দুই ঘরে কেবল ইংরেজি শব্দ/phrase লিখুন—বাংলা অনুবাদ বা বাংলা ব্যাখ্যা নয়। English synonyms/antonyms-এর সূক্ষ্ম পার্থক্য বোঝাতে হলে সংক্ষিপ্ত English gloss ব্যবহার করুন। সব শব্দকে সব প্রসঙ্গে interchangeable বলবেন না।
- বিপরীতার্থক শব্দে কেবল প্রকৃত অর্থবৈপরীত্য থাকলে প্রচলিত antonym দিন। নির্ভরযোগ্য antonym না থাকলে Bengali mode-এ “প্রচলিত বিপরীতার্থক শব্দ নেই” এবং English mode-এ “No established antonym” লিখুন; জোর করে জোড়া বানাবেন না।
- পদ প্রকরণে পদ/শব্দশ্রেণি ও বাক্যে ভূমিকা লিখুন।
- শেষে ক্রিয়া-ভিত্তিক ও বর্ণ-ভিত্তিক ব্যাখ্যা দিন, তবে এগুলিকে প্রতিষ্ঠিত ব্যুৎপত্তির বিকল্প বলে দাবি করবেন না। সূত্রে সমর্থন না থাকলে তা ব্যাখ্যামূলক অনুমান হিসেবে চিহ্নিত করুন।
- কোনো নির্দিষ্ট লেখক, অভিধান বা ব্যক্তির নাম/পদ্ধতির নামে উত্তর দেবেন না; ব্যাখ্যাটি নিজস্ব ও সূত্রনির্ভর রাখুন।
- শুধু JSON ফেরত দিন। প্রতিটি ঘরে তথ্য না থাকলে সংক্ষেপে কী জানা যায়নি বলুন।"""

def analyze(word: str, language: str = "Bengali", mode: str = "Standard"):
    try:
        api_key = st.secrets["GEMINI_API_KEY"]
    except Exception as exc:
        raise RuntimeError(
            "অ্যাপের মালিককে Streamlit settings → Secrets-এ GEMINI_API_KEY যোগ করতে হবে।"
        ) from exc

    payload = {
        "model": MODEL,
        "input": build_prompt(word, language, mode),
        **({"tools": [{"type": "google_search"}]} if mode != "Quick" else {}),
        "generation_config": {"thinking_level": "low"},
        "response_format": {"type": "text", "mime_type": "application/json", "schema": schema_for_mode(mode)},
    }
    try:
        response = requests.post(
            API_URL,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            json=payload,
            timeout=120,
        )
    except requests.RequestException as exc:
        raise RuntimeError("Google API-তে সংযোগ করা যায়নি। ইন্টারনেট সংযোগ পরীক্ষা করে আবার চেষ্টা করুন।") from exc

    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Google API থেকে সঠিক উত্তর পাওয়া যায়নি।") from exc
    if not response.ok:
        error = result.get("error", {})
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise RuntimeError(message or f"Gemini request failed ({response.status_code})")

    output_text = ""
    sources = []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") != "text":
                continue
            output_text += block.get("text", "")
            for annotation in block.get("annotations", []):
                url = annotation.get("url")
                if annotation.get("type") == "url_citation" and isinstance(url, str):
                    title = annotation.get("title")
                    sources.append({
                        "url": url,
                        "title": title if isinstance(title, str) and title else urlparse(url).netloc,
                    })

    if not output_text:
        output_text = "".join(
            item.get("text", "") for item in result.get("outputs", [])
            if item.get("type") == "text"
        ) or result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("বিশ্লেষণের JSON পড়া যায়নি। আবার চেষ্টা করুন।") from exc

    unique_sources = {source["url"]: source for source in sources}
    return data, list(unique_sources.values()), mode


def compare_words(word_a: str, word_b: str, language: str = "Bengali"):
    """Research two words side by side without assuming that resemblance proves kinship."""
    api_key = st.secrets["GEMINI_API_KEY"]
    bengali = language == "Bengali"
    language_name = "বাংলা" if bengali else "English"
    prompt = f"""Compare the {language_name} words “{word_a}” and “{word_b}” as a cautious linguistic research note.
Use Google Search grounding. Separate attested facts from hypotheses. Do not assume that similar sound or meaning proves a shared origin. Distinguish inherited cognacy, borrowing, contact influence, semantic parallel, debated hypothesis, and no established relationship. If evidence is absent, say so. Never invent quotations, dates, pages, roots, citations, or forms. For each word, explain meaning, morphology and etymology only to the extent supported by sources. State when sources disagree or evidence is insufficient.
Return JSON with exactly these string fields: summary, word_a_origin, word_b_origin, shared_history, differences, semantic_comparison, evidence_gaps. Write in {language_name}. Keep the comparison structured and readable."""
    schema = {
        "type": "object",
        "properties": {key: {"type": "string"} for key in (
            "summary", "word_a_origin", "word_b_origin", "shared_history",
            "differences", "semantic_comparison", "evidence_gaps"
        )},
        "required": [
            "summary", "word_a_origin", "word_b_origin", "shared_history",
            "differences", "semantic_comparison", "evidence_gaps"
        ],
    }
    response = requests.post(
        API_URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={
            "model": MODEL,
            "input": prompt,
            "tools": [{"type": "google_search"}],
            "generation_config": {"thinking_level": "low"},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema},
        },
        timeout=180,
    )
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Comparison API returned an unreadable response.") from exc
    if not response.ok:
        error = result.get("error", {})
        raise RuntimeError(error.get("message", f"Comparison request failed ({response.status_code})"))
    output_text = ""
    sources = []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") != "text":
                continue
            output_text += block.get("text", "")
            for annotation in block.get("annotations", []):
                url = annotation.get("url")
                if annotation.get("type") == "url_citation" and isinstance(url, str):
                    sources.append({"url": url, "title": annotation.get("title") or urlparse(url).netloc})
    if not output_text:
        output_text = result.get("output_text", "")
    try:
        data = json.loads(output_text.strip().removeprefix("```json").removesuffix("```").strip())
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Comparison result could not be read as structured JSON.") from exc
    unique_sources = {item["url"]: item for item in sources}
    return data, list(unique_sources.values())



EXPRESSION_CATEGORIES = {
    "বাগধারা / Idiom": "A fixed expression whose meaning is often figurative and cannot be understood only from its individual words.",
    "উদ্ধৃতি / বাণী — Quote / Quotation": "A quotation or famous statement attributed to a specific person or text; verify exact wording and attribution.",
    "নীতিবাক্য — Maxim / Aphorism": "A concise statement expressing a moral, philosophical or practical truth.",
    "আদর্শবাক্য — Motto / Slogan": "A short guiding principle, motto or slogan associated with a person, group or institution.",
    "উপমা ও রূপক — Simile & Metaphor": "Comparisons and figurative expressions; distinguish explicit simile from metaphor.",
    "বচন / ছড়া — Lore / Rhyme": "Traditional sayings, folk wisdom and rhyming expressions, including items such as খনার বচন.",
}


def research_expressions(language: str, topic: str, categories: list, mode: str):
    """Research idioms, quotations, maxims, mottos, figures of speech and folk rhymes."""
    api_key = st.secrets["GEMINI_API_KEY"]
    language_name = "বাংলা" if language == "Bengali" else "English"
    category_notes = "\n".join(f"- {name}: {EXPRESSION_CATEGORIES[name]}" for name in categories)
    depth = (
        "Conduct focused research using approximately 2–4 relevant, credible sources."
        if mode == "Standard" else
        "Conduct broader research across reputable dictionaries, quotation references, literary histories, folklore collections and scholarly sources where relevant."
    )
    prompt = f"""Create a careful, source-grounded reference collection in {language_name}.
Research topic, theme or phrase: “{topic or 'Provide a representative selection across the selected categories'}”.
Selected categories:
{category_notes}

{depth} Use Google Search grounding. Return useful, clearly separated examples for each selected category. For each item, provide the original wording in its original script, a plain-language meaning, context and a natural example of use. If the item is a quotation, give an attribution only when a reliable source supports it; distinguish verified attribution, disputed attribution and unknown authorship. For Bengali folk sayings and ছড়া, distinguish oral tradition from a traceable printed source; do not invent a source, author, date or exact wording. For English quotations and sayings, do not repeat popular misattributions as fact. Distinguish idiom, proverb, maxim, aphorism, motto, slogan, simile and metaphor accurately. Where useful, provide a genuine equivalent in the other language, but label approximate translations and cultural parallels as such—not as exact historical equivalents. Do not fabricate examples to fill a quota. Clearly state when evidence is limited.

Return only JSON with these string fields:
overview, idioms, quotations, maxims_aphorisms, mottos_slogans, similes_metaphors, folk_lore_rhymes, cross_language_equivalents, source_and_attribution_notes, research_gaps.
Use only the selected categories; for unselected categories return an empty string. Write all explanations in {language_name}, preserving original-language expressions and scripts."""
    keys = [
        "overview", "idioms", "quotations", "maxims_aphorisms", "mottos_slogans",
        "similes_metaphors", "folk_lore_rhymes", "cross_language_equivalents",
        "source_and_attribution_notes", "research_gaps",
    ]
    schema = {
        "type": "object",
        "properties": {key: {"type": "string"} for key in keys},
        "required": keys,
    }
    response = requests.post(
        API_URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={
            "model": MODEL,
            "input": prompt,
            "tools": [{"type": "google_search"}],
            "generation_config": {"thinking_level": "low"},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema},
        },
        timeout=240,
    )
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("The research service returned an unreadable response.") from exc
    if not response.ok:
        error = result.get("error", {})
        raise RuntimeError(error.get("message", f"Research request failed ({response.status_code})"))
    output_text = ""
    sources = []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") != "text":
                continue
            output_text += block.get("text", "")
            for annotation in block.get("annotations", []):
                url = annotation.get("url")
                if annotation.get("type") == "url_citation" and isinstance(url, str):
                    sources.append({"url": url, "title": annotation.get("title") or urlparse(url).netloc})
    if not output_text:
        output_text = result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The research response could not be read as structured JSON.") from exc
    return data, list({item["url"]: item for item in sources}.values())


def render_expression_explorer():
    with st.expander("📚 বাগধারা, বাণী, নীতিবাক্য ও ভাষার অলংকার / Idioms, Sayings & Figures of Speech", expanded=False):
        st.write("বাংলা ও ইংরেজি—দুই ভাষাতেই বাগধারা, উদ্ধৃতি, নীতিবাক্য, আদর্শবাক্য, উপমা-রূপক এবং লোকজ বচন ও ছড়া এক জায়গায় খুঁজুন।")
        st.caption("উদ্ধৃতির লেখক, উৎস ও ঐতিহাসিক পরিচয় যাচাই না হলে সেগুলিকে নিশ্চিত তথ্য হিসেবে দেখানো হবে না।")
        with st.form("expression_explorer_form", clear_on_submit=False):
            expression_language = st.radio(
                "গবেষণার ভাষা / Research language",
                ["Bengali", "English"],
                format_func=lambda value: "বাংলা" if value == "Bengali" else "English",
                horizontal=True,
                key="expression_language",
            )
            expression_topic = st.text_input(
                "বিষয়, ভাব বা নির্দিষ্ট বাক্য (ঐচ্ছিক) / Theme or phrase (optional)",
                placeholder="যেমন: জীবন, সময়, বন্ধুত্ব, পরিশ্রম / e.g. life, time, friendship",
                max_chars=160,
            )
            expression_categories = st.multiselect(
                "কোন ধরনের উপাদান খুঁজবেন? / Select categories",
                options=list(EXPRESSION_CATEGORIES),
                default=list(EXPRESSION_CATEGORIES),
                key="expression_categories",
            )
            expression_mode = st.radio(
                "গবেষণার গভীরতা / Research depth",
                ["Standard", "Deep Research"],
                format_func=lambda value: "Standard · মাঝারি" if value == "Standard" else "Deep Research · বিস্তারিত",
                horizontal=True,
                key="expression_mode",
            )
            expression_submit = st.form_submit_button(
                "সংগ্রহ ও গবেষণা শুরু করুন / Research collection",
                type="primary",
                use_container_width=True,
            )
        if expression_submit:
            if not expression_categories:
                st.warning("অন্তত একটি বিভাগ নির্বাচন করুন। / Select at least one category.")
            else:
                with st.spinner("উদাহরণ, ব্যবহার, উৎস ও attribution যাচাই করে সংগ্রহ তৈরি হচ্ছে…"):
                    try:
                        data, sources = research_expressions(
                            expression_language, expression_topic.strip(),
                            expression_categories, expression_mode,
                        )
                        st.session_state["expression_explorer_result"] = {
                            "language": expression_language, "topic": expression_topic.strip(),
                            "mode": expression_mode, "categories": expression_categories,
                            "data": data, "sources": sources,
                        }
                        st.session_state.pop("expression_explorer_error", None)
                    except Exception as exc:
                        st.session_state.pop("expression_explorer_result", None)
                        st.session_state["expression_explorer_error"] = str(exc)
        if st.session_state.get("expression_explorer_error"):
            st.error(st.session_state["expression_explorer_error"])
        saved = st.session_state.get("expression_explorer_result")
        if saved:
            data = saved["data"]
            language = saved["language"]
            labels = [
                ("overview", "সংক্ষিপ্ত পরিচিতি" if language == "Bengali" else "Overview"),
                ("idioms", "বাগধারা / Idioms"),
                ("quotations", "উদ্ধৃতি ও বাণী / Quotations"),
                ("maxims_aphorisms", "নীতিবাক্য / Maxims & Aphorisms"),
                ("mottos_slogans", "আদর্শবাক্য / Mottos & Slogans"),
                ("similes_metaphors", "উপমা ও রূপক / Similes & Metaphors"),
                ("folk_lore_rhymes", "বচন, লোকজ জ্ঞান ও ছড়া / Folk Lore & Rhymes"),
                ("cross_language_equivalents", "অন্য ভাষায় সমতুল্য প্রকাশ / Cross-language Equivalents"),
                ("source_and_attribution_notes", "উৎস ও লেখক-পরিচয় / Sources & Attribution"),
                ("research_gaps", "প্রমাণের ঘাটতি / Research Gaps"),
            ]
            sections = []
            for key, heading in labels:
                value = data.get(key, "")
                if value:
                    sections.append((heading, value))
                    with st.container(border=True):
                        st.markdown(f"**{heading}**")
                        st.markdown(value)
            sources = saved["sources"]
            if sources:
                st.markdown("#### তথ্যসূত্র / Sources")
                for source in sources:
                    st.markdown(f"- [{source.get('title') or source['url']}]({source['url']})")
            report_word = saved["topic"] or ("বাংলা ও ইংরেজি ভাষার প্রকাশভঙ্গি" if language == "Bengali" else "Bengali and English expressions")
            safe_name = re.sub(r"[^\w-]+", "-", report_word).strip("-") or "expressions"
            render_pdf_export(
                "এই সংগ্রহের PDF তৈরি করুন / Create collection PDF",
                "expression_explorer_pdf", f"{safe_name}-expressions.pdf",
                "বাগধারা, বাণী ও ভাষার প্রকাশভঙ্গি" if language == "Bengali" else "Idioms, Sayings & Figures of Speech",
                report_word, language, saved["mode"], sections, sources,
            )
            if st.button("📚 Research Library-তে সংরক্ষণ করুন / Save to Research Library", key="expression_explorer_save"):
                add_to_research_library({
                    "kind": "Expressions & Sayings Collection", "word": report_word,
                    "title": "বাগধারা, বাণী ও ভাষার প্রকাশভঙ্গি" if language == "Bengali" else "Idioms, Sayings & Figures of Speech",
                    "language": language, "mode": saved["mode"],
                    "sections": [[str(heading), str(content)] for heading, content in sections],
                    "sources": [{"title": str(item.get("title", "")), "url": str(item.get("url", ""))} for item in sources],
                })
                st.success("সংগ্রহটি Research Library-তে সংরক্ষিত হয়েছে।")
                st.rerun()

def render_research_notebook():
    with st.expander("📝 Research Notebook — গবেষণা নোট", expanded=False):
        st.write("নিজের পর্যবেক্ষণ, অনিশ্চিত প্রশ্ন, বইয়ের পৃষ্ঠা বা পরবর্তী যাচাইয়ের কাজ লিখে Research Library-তে সংরক্ষণ করুন।")
        with st.form("research_notebook_form", clear_on_submit=False):
            note_title = st.text_input("নোটের শিরোনাম", placeholder="যেমন: আলো শব্দের প্রাকৃত স্তর")
            note_body = st.text_area("গবেষণা নোট", height=180, placeholder="নিজের নোট লিখুন…")
            note_submit = st.form_submit_button("নোটটি Research Library-তে সংরক্ষণ করুন", type="primary")
        if note_submit:
            if not note_title.strip() or not note_body.strip():
                st.warning("নোটের শিরোনাম ও বিষয়বস্তু—দুটিই লিখুন।")
            else:
                add_to_research_library({
                    "kind": "Research Notes", "word": note_title.strip(),
                    "title": note_title.strip(), "language": "Bengali",
                    "mode": "Personal notes", "sections": [["গবেষণা নোট", note_body.strip()]],
                    "sources": [],
                })
                st.success("নোটটি Research Library-তে সংরক্ষিত হয়েছে।")
                st.rerun()


def render_word_comparison():
    with st.expander("⚖️ Compare Two Words — দুটি শব্দের তুলনামূলক গবেষণা", expanded=False):
        st.write("দুটি শব্দের অর্থ, গঠন, ব্যুৎপত্তি ও সম্ভাব্য ঐতিহাসিক সম্পর্ক পাশাপাশি দেখুন। ধ্বনিগত মিলকে একা আত্মীয়তার প্রমাণ ধরা হবে না।")
        with st.form("word_comparison_form", clear_on_submit=False):
            compare_language = st.radio("শব্দের ভাষা", ["Bengali", "English"], horizontal=True, key="compare_language")
            col_a, col_b = st.columns(2)
            with col_a:
                word_a = st.text_input("প্রথম শব্দ", max_chars=80, key="compare_word_a")
            with col_b:
                word_b = st.text_input("দ্বিতীয় শব্দ", max_chars=80, key="compare_word_b")
            compare_submit = st.form_submit_button("দুটি শব্দ তুলনা করুন", type="primary", use_container_width=True)
        if compare_submit:
            if not word_a.strip() or not word_b.strip():
                st.warning("দুটি শব্দই লিখুন।")
            elif word_a.strip().casefold() == word_b.strip().casefold():
                st.warning("তুলনার জন্য দুটি আলাদা শব্দ লিখুন।")
            else:
                with st.spinner("দুটি শব্দের ইতিহাস ও সূত্র তুলনা করা হচ্ছে…"):
                    try:
                        st.session_state["word_comparison_result"] = (
                            word_a.strip(), word_b.strip(), compare_language,
                            *compare_words(word_a.strip(), word_b.strip(), compare_language)
                        )
                        st.session_state.pop("word_comparison_error", None)
                    except Exception as exc:
                        st.session_state.pop("word_comparison_result", None)
                        st.session_state["word_comparison_error"] = str(exc)
        if st.session_state.get("word_comparison_error"):
            st.error(st.session_state["word_comparison_error"])
        saved = st.session_state.get("word_comparison_result")
        if saved:
            a, b, lang, data, sources = saved
            headings = {
                "summary": "সারাংশ" if lang == "Bengali" else "Summary",
                "word_a_origin": f"প্রথম শব্দ: {a}" if lang == "Bengali" else f"First word: {a}",
                "word_b_origin": f"দ্বিতীয় শব্দ: {b}" if lang == "Bengali" else f"Second word: {b}",
                "shared_history": "সম্ভাব্য ঐতিহাসিক সম্পর্ক" if lang == "Bengali" else "Possible shared history",
                "differences": "পার্থক্য" if lang == "Bengali" else "Differences",
                "semantic_comparison": "অর্থগত তুলনা" if lang == "Bengali" else "Semantic comparison",
                "evidence_gaps": "প্রমাণের ঘাটতি ও অনিষ্পন্ন প্রশ্ন" if lang == "Bengali" else "Evidence gaps and unresolved questions",
            }
            sections = []
            for key, heading in headings.items():
                value = data.get(key, "")
                if value:
                    sections.append((heading, value))
                    st.markdown(f"#### {heading}")
                    st.markdown(value)
            if sources:
                st.markdown("#### তথ্যসূত্র / Sources")
                for source in sources:
                    st.markdown(f"- [{source.get('title') or source['url']}]({source['url']})")
            if st.button("তুলনাটি Research Library-তে সংরক্ষণ করুন", key="compare_save_library"):
                add_to_research_library({
                    "kind": "Word Comparison", "word": f"{a} ↔ {b}",
                    "title": f"Word comparison: {a} and {b}", "language": lang,
                    "mode": "Comparative research", "sections": [[str(h), str(v)] for h, v in sections],
                    "sources": [{"title": str(x.get("title", "")), "url": str(x.get("url", ""))} for x in sources],
                })
                st.success("তুলনাটি Research Library-তে সংরক্ষিত হয়েছে।")

def render_corpus_sources(language: str):
    """Show specialist corpus entry points and state their actual coverage."""
    if language == "English":
        st.markdown("**Specialist English corpora / গবেষণার সংগ্রহ**")
        st.markdown(
            "- [Helsinki Corpus browser](https://helsinkicorpus.arts.gla.ac.uk/) — Old, Middle and Early Modern English; access conditions may apply.\n"
            "- [Helsinki Corpus documentation](https://varieng.helsinki.fi/CoRD/corpora/HelsinkiCorpus/) — corpus structure, period labels and metadata.\n"
            "- [EEBO-TCP at University of Michigan](https://quod.lib.umich.edu/e/eebogroup/) — searchable early printed English texts.\n"
            "- [Text Creation Partnership access and bulk-download guide](https://www.textpartnership.net/pages/faq.html) — public text downloads and reuse terms.\n"
            "- [Penn Parsed Corpora of Historical English](https://penn-historical-corpora.uni-mannheim.de/) — historical English text and annotation resources."
        )
        st.caption("These are specialist source entry points, not live corpus API connections. Some corpora require academic access or have specific licences.")
    else:
        st.markdown("**বিশেষায়িত বাংলা পাঠ্য-সংগ্রহ**")
        st.markdown(
            "- [বিচিত্রা — বাংলা রচনা অনুসন্ধান](https://bichitra.jdvu.ac.in/search/bengali_search_bn.php) — রবীন্দ্রনাথের বাংলা রচনার মধ্যে শব্দ/বাক্যাংশ খোঁজার জন্য।\n"
            "- [বিচিত্রা — পাণ্ডুলিপি ও পাঠের সংগ্রহ](https://bichitra.jdvu.ac.in/) — রবীন্দ্র-রচনার পাণ্ডুলিপি, প্রতিলিপি ও মুদ্রিত পাঠ; সমগ্র বাংলা সাহিত্যের corpus নয়।"
        )
        st.caption("বিচিত্রা রবীন্দ্র-রচনাকেন্দ্রিক সংগ্রহ। এটি সরাসরি এই অ্যাপের মধ্যে অনুসন্ধান করা হচ্ছে না; লিঙ্ক খুলে আলাদা করে যাচাই করুন।")


def explore_historical_text(word: str, language: str = "Bengali"):
    """Search digitised historical texts; this is not an exhaustive corpus search."""
    try:
        api_key = st.secrets["GEMINI_API_KEY"]
    except Exception as exc:
        raise RuntimeError("Streamlit Secrets-এ GEMINI_API_KEY যোগ করতে হবে।") from exc
    schema = {"type": "object", "properties": {
        "search_scope": {"type": "string"}, "findings": {"type": "string"},
        "timeline": {"type": "string"},
        "unverified_leads": {"type": "string"}, "no_result_note": {"type": "string"},
        "limitations": {"type": "string"}},
        "required": ["search_scope", "findings", "timeline", "unverified_leads", "no_result_note", "limitations"]}
    if language == "English":
        prompt = (
            f'Search for the exact English word "{word}" in digitised historical texts and historical corpora. '
            "Run a broad multi-angle search across Old English, Middle English, Early Modern English and Modern English where relevant. Prioritise historical dictionaries and text collections such as the Oxford English Dictionary (consult only accessible entries; do not imply subscription access), Middle English Dictionary, Dictionary of Old English resources, the Helsinki Corpus (730–1710), EEBO-TCP, Penn Parsed Corpora of Historical English, Corpus of Middle English Prose and Verse, Google Books, Internet Archive, HathiTrust catalogue, historical newspapers and academic corpora. Bichitra may be used only for relevant English translations or writings by Tagore, not as a general English corpus. Respect access and licence conditions. "
            "Search the headword, historically attested spelling variants, inflected forms and relevant compounds. Explain the basis for variants; do not invent them. Search for actual contextual quotations and concordance evidence, not just dictionary definitions. "
            "Aim for 8-15 distinct, independently traceable occurrences across periods and genres when evidence supports that many. If fewer than 8 can be verified, return all verified examples and explain the limitation; never pad with guesses or duplicate passages. "
            "Create a separate 'timeline' JSON field in addition to the detailed findings. Build a concise chronological timeline ONLY from occurrences already listed in findings; do not add events, dates, quotations or sources that are not present there. Include each distinct occurrence once, earliest first. Each timeline entry must contain: date/date range exactly as supported (retain c./uncertain wording), historical spelling, work/author, a very short quotation only if present in findings, contextual meaning, evidence class, and the exact source URL already attached to that occurrence. If date order cannot be established, say so. Do not convert manuscript dates into composition dates. If fewer than two traceable dated occurrences exist, explain that a reliable timeline cannot yet be drawn rather than filling gaps. Format each event as a separate Markdown subheading and concise bullets. ""FORMAT THE FINDINGS FOR EASY READING: use a separate Markdown heading for each period; then give every occurrence its own subheading such as '### 1. Old English — Beowulf'. Put the short quotation on its own blockquote line. Put author/work, date and dating basis, genre, edition, page/line, contextual sense and evidence class in separate concise bullets. Put the direct source URL on its own Source bullet. Leave a blank line between every occurrence. Never run multiple numbered occurrences together in one paragraph. Group chronologically and do not count the same passage in multiple editions as separate occurrences. "
            "DISTINGUISH EVIDENCE LEVELS: label a passage 'Primary text directly inspected' only when the actual passage is visible in the source; 'Scholarly edition inspected' when the passage is visible in an edition; 'Historical dictionary quotation' when the dictionary reproduces the dated quotation; 'Search-result citation only' when only a search result or landing page is available; otherwise 'Unverified lead'. Never call an occurrence verified merely because Google attached a URL citation to the generated answer. Put the most relevant source URL beside each individual occurrence; do not use one general bibliography link to imply support for several unrelated examples. Distinguish a historical dictionary's quotation evidence from direct inspection of the underlying primary text. Never invent quotations, dates, pages, authors, variant spellings, shelfmarks or URLs. If a source merely mentions a title or word without showing the passage, do not present it as a verified quotation. "
            "Keep unverified leads separate. Include a search coverage note listing periods, genres, variants and repositories actually searched, plus important gaps. State that web search is not an exhaustive corpus search and absence of a result does not prove historical absence. Write the report in English."
        )
    else:
        prompt = (
            f'Search for exact {language} word "{word}" in digitised historical texts. '
            "Run a broad, multi-angle search rather than stopping after the first two examples. Search separately across: Charyapada; early and medieval Bengali poetry; Mangal-kavya; Vaishnava and Shakta literature; narrative and folk literature; prose and letters; early printed Bengali books and newspapers; historical dictionaries; scholarly editions; academic articles and digitised text repositories. For Tagore-era Bengali usage, include Bichitra (Jadavpur University) as a specialised Tagore-text collection only; never imply it covers all Bengali literature. "
            "Search the exact modern spelling and plausible historically attested spelling variants, inflected forms and orthographic variants. Do not invent variants: explain the basis for each searched variant. Search for quotations and concordance/context passages, not only dictionary entries or general pages. "
            "Aim to return 8-15 distinct, independently traceable occurrences when the available evidence genuinely supports that many. Cover different periods and genres. If fewer than 8 can be verified, return all that can be verified and explicitly state that the evidence found is limited; never pad the list with guesses or duplicate passages. "
            "findings-এর পাশাপাশি আলাদা 'timeline' JSON field তৈরি করুন। Timeline কেবল findings-এ আগে থেকেই থাকা occurrence থেকে তৈরি হবে; নতুন ঘটনা, তারিখ, উদ্ধৃতি বা সূত্র যোগ করবেন না। প্রতিটি স্বতন্ত্র ব্যবহার একবার করে কালানুক্রমে, প্রাচীন থেকে আধুনিক সাজান। প্রতিটি timeline entry-তে findings-এ সমর্থিত তারিখ/সময়কাল (c. বা অনিশ্চয়তার ভাষা অপরিবর্তিত রেখে), ঐতিহাসিক বানান, গ্রন্থ/লেখক, findings-এ থাকা খুব ছোট উদ্ধৃতি, প্রসঙ্গগত অর্থ, প্রমাণের ধরন এবং সেই occurrence-এর সঙ্গে যুক্ত হুবহু URL দিন। পাণ্ডুলিপির তারিখকে রচনার তারিখে রূপান্তর করবেন না। তারিখের ক্রম স্থির করা না গেলে তা বলুন। অন্তত দুটি traceable তারিখযুক্ত ব্যবহার না থাকলে জোর করে timeline বানাবেন না; নির্ভরযোগ্য timeline তৈরির মতো প্রমাণ নেই বলে জানান। প্রতিটি timeline event আলাদা Markdown subheading ও ছোট bullet-এ লিখুন। ""ফলাফল সহজে পড়ার জন্য Markdown বিন্যাস বাধ্যতামূলক: প্রতিটি সাহিত্য-যুগের জন্য আলাদা heading দিন; প্রতিটি ব্যবহার আলাদা subheading-এ লিখুন (যেমন ### ১. প্রাচীন বাংলা — গ্রন্থের নাম)। সংক্ষিপ্ত মূল উদ্ধৃতি আলাদা blockquote লাইনে দিন। লেখক/গ্রন্থ, তারিখ ও তারিখ নির্ধারণের ভিত্তি, সাহিত্যধারা, সংস্করণ, পৃষ্ঠা/পদ/পঙ্‌ক্তি, প্রসঙ্গগত অর্থ ও প্রমাণের ধরন আলাদা ছোট bullet-এ লিখুন। সরাসরি উৎসের URL আলাদা Source bullet-এ দিন। প্রতিটি ব্যবহারের মাঝে একটি ফাঁকা লাইন রাখুন। একাধিক নম্বরযুক্ত ব্যবহার কখনো একই paragraph-এ জুড়বেন না। কালানুক্রম বজায় রাখুন এবং একই উদ্ধৃতিকে একাধিক সংস্করণে আলাদা ব্যবহার হিসেবে গণনা করবেন না। "
            "প্রমাণের স্তর স্পষ্টভাবে চিহ্নিত করুন: মূল পাঠ্য সরাসরি দেখা হলে 'মূল পাঠ্য সরাসরি দেখা হয়েছে'; scholarly edition-এ উদ্ধৃতি দেখা গেলে 'সম্পাদিত পাঠে উদ্ধৃতি দেখা হয়েছে'; ঐতিহাসিক অভিধানে উদ্ধৃতি পুনর্মুদ্রিত হলে 'ঐতিহাসিক অভিধানের উদ্ধৃতি'; কেবল search result বা landing page পাওয়া গেলে 'শুধু search-result citation'; অন্যথায় 'আরও যাচাই প্রয়োজন'। Gemini উত্তরের সঙ্গে Google URL citation যুক্ত হয়েছে—শুধু এই কারণে কোনো ব্যবহারকে যাচাইকৃত বলবেন না। প্রতিটি ব্যবহারের পাশে তার নিজস্ব প্রাসঙ্গিক URL দিন; একটি সাধারণ bibliography link দিয়ে একাধিক আলাদা উদ্ধৃতির প্রমাণ দাবি করবেন না। কোনো উদ্ধৃতি, সাল, পৃষ্ঠা, লেখক, বানান, পাণ্ডুলিপির shelfmark বা URL বানাবেন না। অভিধানের headword কোনো তারিখযুক্ত মূল-পাঠ্য ব্যবহার নয়। মূল পাঠ, আধুনিক সম্পাদিত সংস্করণ, catalogue record ও secondary discussion আলাদা করুন। উৎসে শব্দটি বা গ্রন্থের নাম থাকলেও প্রকৃত উদ্ধৃতি দৃশ্যমান না হলে সেটিকে যাচাইকৃত উদ্ধৃতি বলবেন না। "
            "Keep unverified leads in a separate section. Include a search coverage note listing periods, genres, spelling variants and repository types actually searched, and identify important gaps. State that web search is not an exhaustive corpus search and no result does not prove historical absence. Write the report in Bengali."
        )
    payload = {"model": MODEL, "input": prompt, "tools": [{"type": "google_search"}],
        "generation_config": {"thinking_level": "medium"},
        "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}}
    try:
        response = requests.post(API_URL, headers={"Content-Type": "application/json", "x-goog-api-key": api_key}, json=payload, timeout=(20, 240))
    except requests.Timeout as exc:
        raise RuntimeError(
            "Google API উত্তর দিতে বেশি সময় নিয়েছে (৪ মিনিটের মধ্যে সাড়া পাওয়া যায়নি)। "
            "এটি network timeout; একটু পরে আবার চেষ্টা করুন।"
        ) from exc
    except requests.ConnectionError as exc:
        detail = str(exc).splitlines()[0][:240] if str(exc) else "অজানা network connection error"
        raise RuntimeError(
            f"Google API-র সঙ্গে network connection তৈরি করা যায়নি ({type(exc).__name__}: {detail})। "
            "এটি API key প্রকাশ না করেই সংযোগ-সমস্যার বিস্তারিত দেখাচ্ছে। একটু পরে আবার চেষ্টা করুন।"
        ) from exc
    except requests.RequestException as exc:
        raise RuntimeError(
            f"ঐতিহাসিক অনুসন্ধানের request ব্যর্থ হয়েছে ({type(exc).__name__}: {str(exc)[:240]})। "
            "একটু পরে আবার চেষ্টা করুন।"
        ) from exc
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("ঐতিহাসিক অনুসন্ধান থেকে সঠিক উত্তর পাওয়া যায়নি।") from exc
    if not response.ok:
        error = result.get("error", {})
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise RuntimeError(message or f"Historical text search failed ({response.status_code})")
    output_text, sources = "", []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") != "text":
                continue
            block_text = block.get("text", "")
            output_text += block_text
            for annotation in block.get("annotations", []):
                url = annotation.get("url")
                if annotation.get("type") == "url_citation" and isinstance(url, str):
                    title = annotation.get("title")
                    start_index = annotation.get("start_index")
                    end_index = annotation.get("end_index")
                    attributed_text = ""
                    if isinstance(start_index, int) and isinstance(end_index, int) and 0 <= start_index <= end_index:
                        try:
                            attributed_text = block_text.encode("utf-8")[start_index:end_index].decode("utf-8", errors="replace").strip()
                        except (AttributeError, UnicodeError):
                            attributed_text = ""
                    sources.append({
                        "url": url,
                        "title": title if isinstance(title, str) and title else urlparse(url).netloc,
                        "attributed_text": attributed_text,
                    })
    if not output_text:
        output_text = "".join(item.get("text", "") for item in result.get("outputs", []) if item.get("type") == "text") or result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("ঐতিহাসিক অনুসন্ধানের ফলাফল পড়া যায়নি। আবার চেষ্টা করুন।") from exc
    unique_sources = {}
    for item in sources:
        existing = unique_sources.setdefault(item["url"], {
            "url": item["url"], "title": item["title"], "attributed_segments": []
        })
        if item.get("attributed_text") and item["attributed_text"] not in existing["attributed_segments"]:
            existing["attributed_segments"].append(item["attributed_text"])
    return data, list(unique_sources.values())


def render_historical_source_audit(data: dict, sources: list, language: str = "Bengali"):
    """Show URL-to-search-citation matches without claiming a match proves a historical claim."""
    findings = data.get("findings") or ""
    leads = data.get("unverified_leads") or ""
    mentioned_urls = set(url.rstrip(".,;:!?)]}") for url in re.findall(r"https?://\S+", findings))
    lead_urls = set(url.rstrip(".,;:!?)]}") for url in re.findall(r"https?://\S+", leads))
    source_by_url = {item.get("url", "").rstrip("/"): item for item in sources if item.get("url")}
    matched = sorted(url for url in mentioned_urls if url.rstrip("/") in source_by_url)
    unmatched = sorted(url for url in mentioned_urls if url.rstrip("/") not in source_by_url)
    bengali = language == "Bengali"
    title = "উদ্ধৃতি ও search citation যাচাই" if bengali else "Quotation and search-citation check"
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if matched:
            st.success(f"{len(matched)}টি URL Gemini-র Google Search citation তালিকার সঙ্গে মিলেছে।" if bengali else f"{len(matched)} URL(s) match Gemini's Google Search citation list.")
            for url in matched:
                item = source_by_url[url.rstrip("/")]
                st.markdown(f"- [{item.get('title') or url}]({item['url']})")
                for segment in item.get("attributed_segments", [])[:2]:
                    st.caption(("Gemini উত্তরের যে অংশে citation যুক্ত: " if bengali else "Answer segment attributed to this citation: ") + segment[:420])
        else:
            st.warning("মূল ফলাফলে এমন কোনো URL পাওয়া যায়নি যা Google Search citation-এর সঙ্গে মেলে।" if bengali else "No URL in the findings matched a Google Search citation.")
        if unmatched:
            st.warning("নিচের URL-গুলি ফলাফলে উল্লেখ আছে, কিন্তু এই অনুসন্ধানের Google Search citation তালিকায় নেই:" if bengali else "These URLs appear in the findings but not in this search's Google Search citation list:")
            for url in unmatched:
                st.markdown(f"- {url}")
        if lead_urls:
            st.caption(f"আরও যাচাই প্রয়োজন এমন সূত্রে {len(lead_urls)}টি URL আছে। এগুলিকে যাচাইকৃত ব্যবহার হিসেবে গণ্য করা হয়নি।" if bengali else f"The unverified-leads section contains {len(lead_urls)} URL(s); these are not counted as verified occurrences.")
        st.info("গুরুত্বপূর্ণ: citation match মানে Google এই URL-টিকে Gemini উত্তরের একটি অংশের সঙ্গে যুক্ত করেছে। এটি নিজে থেকে প্রমাণ করে না যে মূল পাণ্ডুলিপি/গ্রন্থে উদ্ধৃতি, তারিখ বা পৃষ্ঠা স্বাধীনভাবে যাচাই করা হয়েছে।" if bengali else "Important: a citation match means Google attached this URL to a segment of Gemini's answer. It does not independently prove that the quotation, date or page was checked in the original manuscript or book.")
    with st.expander("অনুসন্ধানে পাওয়া সব Google Search citation" if bengali else "All Google Search citations returned"):
        if sources:
            for item in sources:
                st.markdown(f"- [{item.get('title') or item['url']}]({item['url']})")
                for segment in item.get("attributed_segments", [])[:1]:
                    st.caption(("উত্তরের সঙ্গে যুক্ত অংশ: " if bengali else "Attributed answer segment: ") + segment[:420])
        else:
            st.caption("এই অনুসন্ধানে Google Search citation পাওয়া যায়নি।" if bengali else "No Google Search citations were returned.")


st.markdown("## 1 · বাংলা শব্দ বিশ্লেষণ / Bengali Word Analysis")
st.caption("বাংলা শব্দের জন্য নিচের অনুসন্ধান বাক্স ব্যবহার করুন। English শব্দের জন্য একটু নিচে আলাদা English panel রয়েছে।")
st.markdown("### গবেষণার স্তর / Research mode")
research_mode = st.radio(
    "কতটা বিস্তারিত বিশ্লেষণ চান?",
    options=["Quick", "Standard", "Deep Research"],
    format_func=lambda mode: {
        "Quick": "Quick · দ্রুত",
        "Standard": "Standard · মাঝারি",
        "Deep Research": "Deep Research · বিস্তারিত",
    }[mode],
    horizontal=True,
    index=1,
)
st.info(MODE_DESCRIPTIONS[research_mode])

with st.form("word-search", clear_on_submit=False):
    word = st.text_input("বাংলা শব্দ / Bengali word", placeholder="একটি বাংলা শব্দ লিখুন…", max_chars=80)
    submitted = st.form_submit_button("বাংলা শব্দ বিশ্লেষণ  →", type="primary", use_container_width=True)

if submitted:
    if not word.strip():
        st.warning("একটি বাংলা শব্দ লিখুন।")
    else:
        st.session_state.pop("word_analysis_pdf", None)
        st.session_state.pop("word_analysis_pdf_filename", None)
        st.session_state.pop("word_analysis_pdf_error", None)
        with st.spinner("দ্রুত অভিধান বিশ্লেষণ চলছে…" if research_mode == "Quick" else "ওয়েব সূত্র যাচাই ও বিশ্লেষণ চলছে…"):
            try:
                st.session_state["word_analysis"] = analyze(word.strip(), "Bengali", research_mode)
                st.session_state.pop("analysis_error", None)
            except RuntimeError as exc:
                st.session_state.pop("word_analysis", None)
                st.session_state["analysis_error"] = str(exc)

if st.session_state.get("analysis_error"):
    st.error(st.session_state["analysis_error"])

def _is_public_web_host(host: str) -> bool:
    """Reject local, private, reserved and otherwise non-public redirect targets."""
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, None)}
        return bool(addresses) and all(ipaddress.ip_address(value).is_global for value in addresses)
    except (OSError, ValueError):
        return False


def resolve_google_grounding_url(url: str) -> str:
    """Resolve only Google's known grounding redirect, without following arbitrary redirect chains."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname != "vertexaisearch.cloud.google.com":
        return url
    try:
        response = requests.get(url, allow_redirects=False, stream=True, timeout=(4, 8))
        location = response.headers.get("Location", "")
        response.close()
        if not location:
            return url
        from urllib.parse import urljoin
        target = urljoin(url, location)
        target_parts = urlparse(target)
        if target_parts.scheme not in ("http", "https") or not target_parts.hostname:
            return url
        if not _is_public_web_host(target_parts.hostname):
            return url
        return target
    except requests.RequestException:
        return url


def _normalise_source_url(url: str) -> str:
    resolved = resolve_google_grounding_url(str(url or "").strip())
    parsed = urlparse(resolved)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    return resolved.rstrip("/")


def classify_source_hint(url: str) -> str:
    """Classify the resolved URL by domain pattern only; this is not a reliability verdict."""
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return "Unknown domain"
    if host.endswith((".gov", ".gov.in", ".gov.uk", ".gov.bd")):
        return "Government domain"
    if host.endswith((".edu", ".ac.in", ".ac.uk", ".edu.bd")):
        return "Academic institution domain"
    if host in ("doi.org", "www.doi.org") or host.endswith("crossref.org"):
        return "DOI / scholarly identifier"
    if any(host == token or host.endswith("." + token) for token in ("jstor.org", "oup.com", "cambridge.org", "brill.com", "springer.com", "tandfonline.com", "wiley.com", "sciencedirect.com")):
        return "Academic publisher / research platform"
    if any(host == token or host.endswith("." + token) for token in ("archive.org", "hathitrust.org", "books.google.com", "eebo.chadwyck.com", "eebo.org")):
        return "Digital archive / library platform"
    if any(token in host for token in ("blogspot.", "wordpress.com", "medium.com", "wikipedia.org")):
        return "General / community reference site"
    return "Unclassified domain"


def render_claim_evidence_ledger(data: dict, sources: list, language: str = "Bengali"):
    """Turn evidence-panel bullets into a transparent claim-to-citation ledger."""
    bengali = language == "Bengali"
    evidence = data.get("evidence_panel") or data.get("reliability_note") or ""
    source_by_url = {}
    for item in sources:
        original_url = item.get("url", "")
        canonical_url = _normalise_source_url(original_url)
        if canonical_url:
            source_by_url[canonical_url] = {
                **item, "resolved_url": canonical_url,
                "was_redirect": canonical_url != str(original_url).rstrip("/"),
            }
    rows = []
    for raw in evidence.splitlines():
        line = raw.strip()
        if not line or not re.match(r"^(?:[-*•]|\d+[.)])\s+", line):
            continue
        urls = re.findall(r"https?://\S+", line)
        confidence_match = re.search(r"(Established|Probable|Debated|Disputed|Speculative|Unverified|No evidence found)", line, re.I)
        claim = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line)
        claim = re.sub(r"https?://\S+", "[URL]", claim).strip()
        if len(claim) > 360:
            claim = claim[:357] + "..."
        for url in urls:
            url = url.rstrip(".,;:!?)]}")
            canonical_url = _normalise_source_url(url)
            matched = source_by_url.get(canonical_url)
            display_url = matched.get("resolved_url") if matched else canonical_url or url
            rows.append({
                "claim": claim,
                "confidence": confidence_match.group(1) if confidence_match else ("Not stated" if not bengali else "উল্লেখ নেই"),
                "url": display_url,
                "citation_match": bool(matched),
                "title": matched.get("title", "") if matched else "",
                "domain_hint": classify_source_hint(display_url),
                "was_redirect": bool(matched and matched.get("was_redirect")),
            })
        if not urls:
            rows.append({
                "claim": claim,
                "confidence": confidence_match.group(1) if confidence_match else ("Not stated" if not bengali else "উল্লেখ নেই"),
                "url": "",
                "citation_match": False,
                "title": "",
                "domain_hint": "No URL supplied",
            })
    gap_lines = []
    gap_mode = False
    for raw_line in evidence.splitlines():
        line = raw_line.strip()
        if re.match(r"^#{1,4}\\s*", line):
            gap_mode = bool(re.search(r"missing evidence|unresolved|research gap|প্রমাণের ঘাটতি|অনিষ্পন্ন|যাচাই প্রয়োজন", line, re.I))
            continue
        if gap_mode and line:
            gap_lines.append(line)
    heading = "দাবি-ভিত্তিক প্রমাণ তালিকা" if bengali else "Claim-by-claim evidence ledger"
    with st.expander(heading, expanded=False):
        st.caption(
            "এটি evidence panel-এর দাবিগুলিকে সাজিয়ে দেখায়। Domain label কেবল URL-এর ধরন সম্পর্কে ইঙ্গিত; এটি উৎসের মান, বক্তব্যের সত্যতা বা উদ্ধৃতির যথার্থতা যাচাই করে না।"
            if bengali else
            "This organises claims from the evidence panel. Domain labels are hints based on the URL only; they do not verify source quality, claim accuracy or quotation authenticity."
        )
        if gap_lines:
            st.markdown("**গবেষণার ঘাটতি / Research gaps**")
            for gap in gap_lines:
                clean_gap = re.sub(r"^[-*•]\\s+", "", gap)
                st.markdown(f"- {clean_gap}")
        if not rows:
            st.info("প্রমাণ-প্যানেলে আলাদা দাবি-বুলেট পাওয়া যায়নি।" if bengali else "No separately formatted claim bullets were found in the evidence panel.")
        for index, row in enumerate(rows, 1):
            st.markdown(f"**{index}. {row['claim']}**")
            cols = st.columns(2)
            cols[0].caption(("বিশ্বাসমাত্রা: " if bengali else "Confidence: ") + row["confidence"])
            cols[1].caption(("Citation match: " if bengali else "Citation match: ") + ("হ্যাঁ" if row["citation_match"] else "না" if bengali else "Yes" if row["citation_match"] else "No"))
            if row["url"]:
                st.markdown(f"- [{row['title'] or row['url']}]({row['url']})")
                st.caption(("Citation URL Google redirect থেকে resolve করা হয়েছে। " if bengali and row.get("was_redirect") else "Resolved from Google's redirect URL. " if row.get("was_redirect") else "") + ("Domain hint: " if bengali else "Domain hint: ") + row["domain_hint"])
            else:
                st.caption("এই দাবির পাশে URL দেওয়া হয়নি।" if bengali else "No URL was supplied beside this claim.")


def render_analysis(result_key: str, section_title: str, language: str = "Bengali"):
    if not st.session_state.get(result_key):
        return
    data, sources, result_mode = st.session_state[result_key]
    st.divider()
    st.subheader(section_title)
    st.title(data.get("word") or "শব্দ")
    st.caption("ওয়েব-সূত্রভিত্তিক বিশ্লেষণ  ·  " + (data.get("pronunciation") or "উচ্চারণ অনির্দিষ্ট"))
    evidence_title = "Research Reliability & Evidence" if language == "English" else "গবেষণার নির্ভরযোগ্যতা ও প্রমাণ"
    with st.container(border=True):
        st.markdown(f"**{evidence_title}**")
        if result_mode == "Quick":
            st.caption("Quick: প্রাথমিক ভাষাগত উত্তর; বাহ্যিক উৎস দিয়ে যাচাই করা হয়নি।")
        elif result_mode == "Standard":
            st.caption("Standard: প্রধান দাবির পক্ষে ব্যবহৃত উৎস ও confidence দেখুন।")
        else:
            st.caption("Deep Research: দাবি-ভিত্তিক প্রমাণ, বিরোধী মত ও অনিশ্চয়তার বিস্তারিত মূল্যায়ন।")
        evidence_text = data.get("evidence_panel") or data.get("reliability_note") or "প্রমাণের পর্যাপ্ত বিবরণ পাওয়া যায়নি।"
        st.markdown(evidence_text)
        if result_mode != "Quick":
            render_claim_evidence_ledger(data, sources, language)
        if result_mode != "Quick":
            # Only match URLs that are both mentioned for a claim and returned by Google grounding.
            urls_mentioned = set(re.findall(r"https?://[^\s)\]>]+", evidence_text))
            source_by_url = {item["url"]: item for item in sources}
            matched = [source_by_url[url] for url in urls_mentioned if url in source_by_url]
            unmatched_urls = [url for url in urls_mentioned if url not in source_by_url]
            st.markdown("**Claim-to-source links / দাবির সঙ্গে সূত্রের মিল**")
            if matched:
                for item in matched:
                    st.markdown(f"- [{item['title']}]({item['url']}) — URLটি প্রমাণ-প্যানেলে উল্লেখিত এবং সার্চ citation-এ পাওয়া গেছে।")
            else:
                st.caption("কোনো claim-এর সঙ্গে সরাসরি মেলানো URL পাওয়া যায়নি।")
            if unmatched_urls:
                st.warning("প্রমাণ-প্যানেলে এমন URL আছে যা এই অনুসন্ধানের citation তালিকায় মেলেনি। এগুলো যাচাইকৃত সূত্র নয়।")
            unassigned = [item for item in sources if item["url"] not in urls_mentioned]
            if unassigned:
                with st.expander("অন্যান্য অনুসন্ধান-সূত্র (নির্দিষ্ট দাবির সঙ্গে মেলানো হয়নি)"):
                    for item in unassigned:
                        st.markdown(f"- [{item['title']}]({item['url']})")
    pdf_sections = [(label if language == "Bengali" else {
        "linguistic_profile": "Complete Linguistic Profile",
                        "synonyms": "Synonyms", "antonyms": "Antonyms", "historical_semantics": "Historical Semantics",
        "textual_evidence": "Textual Evidence & Quotations", "bibliography": "Bibliography",
        "phonology_orthography": "Phonology, IPA & Spelling History", "dialectology_register": "Dialects & Register",
        "grammar_morphology": "Grammar & Morphology", "collocations_idioms": "Collocations, Idioms & Proverbs",
    }.get(key, label), data.get(key, "")) for key, label in FIELDS if key in MODE_FIELDS[result_mode] and key not in ("evidence_panel", "reliability_note")]
    pdf_sections.insert(0, ("গবেষণার নির্ভরযোগ্যতা ও প্রমাণ" if language == "Bengali" else "Research Reliability & Evidence", data.get("evidence_panel") or data.get("reliability_note", "")))
    safe_word = re.sub(r"[^\w-]+", "-", str(data.get("word") or "word")).strip("-") or "word"
    render_pdf_export(
        "গবেষণা প্রতিবেদন PDF তৈরি করুন" if language == "Bengali" else "Create research report PDF",
        f"{result_key}_pdf", f"{safe_word}-word-analysis.pdf",
        "শব্দ গবেষণা প্রতিবেদন" if language == "Bengali" else "Word Research Report",
        data.get("word") or "Word", language, result_mode, pdf_sections, sources,
    )
    if st.button("📚 Library-তে সংরক্ষণ করুন", key=f"{result_key}_save_library"):
        add_to_research_library({
            "kind": "Word Analysis", "word": str(data.get("word") or "Word"),
            "title": "শব্দ গবেষণা প্রতিবেদন" if language == "Bengali" else "Word Research Report",
            "language": language, "mode": result_mode,
            "filename": f"{safe_word}-word-analysis.pdf",
            "sections": [[str(heading), str(content)] for heading, content in pdf_sections if content],
            "sources": [{"title": str(item.get("title", "")), "url": str(item.get("url", ""))} for item in sources],
        })
        st.toast("গবেষণাটি Research Library-তে সংরক্ষিত হয়েছে।")
        st.rerun()
    selected_fields = [(key, label) for key, label in FIELDS if key in MODE_FIELDS[result_mode] and key not in ("evidence_panel", "reliability_note")]
    st.caption({"Quick": "Quick analysis", "Standard": "Standard research", "Deep Research": "Deep historical research"}[result_mode])
    for start in range(0, len(selected_fields), 2):
        columns = st.columns(2)
        for column, (key, label) in zip(columns, selected_fields[start:start + 2]):
            with column:
                with st.container(border=True):
                    english_labels = {
                        "synonyms": "Synonyms", "antonyms": "Antonyms",
                        "historical_semantics": "Historical Semantics",
                        "textual_evidence": "Textual Evidence & Quotations",
                        "bibliography": "Bibliography",
                        "phonology_orthography": "Phonology, IPA & Spelling History",
                        "dialectology_register": "Dialects & Register",
                        "grammar_morphology": "Grammar & Morphology",
                        "collocations_idioms": "Collocations, Idioms & Proverbs",
                    }
                    display_label = english_labels.get(key, label) if language == "English" else label
                    st.markdown(f"**{display_label}**")
                    st.write(data.get(key) or "প্রযোজ্য নয় / নির্ভরযোগ্য তথ্য পাওয়া যায়নি।")
    if result_mode == "Quick":
        st.caption("Quick mode-এ বাহ্যিক ওয়েব অনুসন্ধান করা হয়নি; এটি দ্রুত প্রাথমিক অভিধান-উত্তর।")
    else:
        st.subheader("ওয়েবে ব্যবহৃত সূত্র")
        if sources:
            for source in sources:
                url = source["url"]
                if urlparse(url).scheme in ("https", "http"):
                    st.caption(source["title"])
                    st.link_button("সূত্র খুলুন", url)
            st.caption("সূত্রগুলো অনুসন্ধান-উত্তরের ভিত্তি। ব্যুৎপত্তি ও ভাষাতাত্ত্বিক দাবি মূল সূত্রে মিলিয়ে নিন।")
        else:
            st.caption("এই অনুরোধে Google Search citation দেয়নি। ব্যুৎপত্তি-সংক্রান্ত দাবিগুলো যাচাই করে নিন।")

render_analysis("word_analysis", "বাংলা শব্দ বিশ্লেষণ")

with st.expander("📜 Historical Text Explorer — ঐতিহাসিক পাঠ্য অনুসন্ধান", expanded=False):
    st.write("বিভিন্ন যুগ, সাহিত্যধারা, বানানরূপ ও ডিজিটাইজড ঐতিহাসিক সংগ্রহে বিস্তৃত অনুসন্ধান করুন। পর্যাপ্ত প্রমাণ থাকলে ৮–১৫টি পৃথক ব্যবহার দেখাবে; কম পাওয়া গেলে জোর করে সংখ্যা পূরণ করবে না। এটি ওয়েব-ভিত্তিক অনুসন্ধান, সম্পূর্ণ corpus search নয়।")
    render_corpus_sources("Bengali")
    with st.form("historical-text-explorer-form", clear_on_submit=False):
        historical_word = st.text_input("যে বাংলা শব্দের প্রাচীন ব্যবহার খুঁজবেন", placeholder="যেমন: আলো", max_chars=80)
        historical_submit = st.form_submit_button("ঐতিহাসিক পাঠ্য খুঁজুন", type="primary", use_container_width=True)
    if historical_submit:
        if not historical_word.strip():
            st.warning("একটি বাংলা শব্দ লিখুন।")
        else:
            st.session_state.pop("historical_text_pdf", None)
            st.session_state.pop("historical_text_pdf_filename", None)
            st.session_state.pop("historical_text_pdf_error", None)
            with st.spinner("ডিজিটাইজড ঐতিহাসিক পাঠ্য ও গবেষণা-সূত্র খোঁজা হচ্ছে…"):
                try:
                    st.session_state["historical_text_result"] = explore_historical_text(historical_word.strip(), "Bengali")
                    st.session_state.pop("historical_text_error", None)
                except RuntimeError as exc:
                    st.session_state.pop("historical_text_result", None)
                    st.session_state["historical_text_error"] = str(exc)
    if st.session_state.get("historical_text_error"):
        st.error(st.session_state["historical_text_error"])
    if st.session_state.get("historical_text_result"):
        historical_data, historical_sources = st.session_state["historical_text_result"]
        st.markdown("### ঐতিহাসিক Timeline")
        with st.container(border=True):
            st.caption("প্রাচীন থেকে আধুনিক: কেবল অনুসন্ধানে পাওয়া তারিখযুক্ত ব্যবহার থেকে সাজানো। এটি findings-এর সারাংশ, নতুন প্রমাণ নয়।")
            timeline_text = historical_data.get("timeline") or "এই অনুসন্ধানে নির্ভরযোগ্য কালানুক্রমিক timeline তৈরির মতো পর্যাপ্ত তারিখযুক্ত ব্যবহার পাওয়া যায়নি।"
            st.markdown(timeline_text)
        st.markdown("### বিস্তারিত ঐতিহাসিক প্রমাণ")
        with st.container(border=True):
            st.markdown("#### যাচাইযোগ্য পাঠ্য-উদাহরণ")
            st.markdown(historical_data.get("findings") or "যাচাইযোগ্য উদ্ধৃতি পাওয়া যায়নি।")
        with st.expander("অনুসন্ধানের পরিধি ও সীমাবদ্ধতা"):
            st.markdown(historical_data.get("search_scope") or "পরিধি নির্দিষ্ট করা হয়নি।")
            if historical_data.get("limitations"):
                st.markdown(historical_data["limitations"])
        if historical_data.get("no_result_note"):
            st.info(historical_data["no_result_note"])
        if historical_data.get("unverified_leads"):
            with st.expander("আরও যাচাই প্রয়োজন এমন সূত্র"):
                st.markdown(historical_data["unverified_leads"])
        render_historical_source_audit(historical_data, historical_sources, "Bengali")
        historical_sections = [
            ("ঐতিহাসিক Timeline", historical_data.get("timeline", "")),
            ("যাচাইযোগ্য পাঠ্য-উদাহরণ", historical_data.get("findings", "")),
            ("অনুসন্ধানের পরিধি", historical_data.get("search_scope", "")),
            ("আরও যাচাই প্রয়োজন এমন সূত্র", historical_data.get("unverified_leads", "")),
            ("সীমাবদ্ধতা", historical_data.get("limitations", "")),
        ]
        historical_filename_word = re.sub(r"[^\w-]+", "-", historical_word.strip()).strip("-") or "word"
        render_pdf_export(
            "ঐতিহাসিক গবেষণা PDF তৈরি করুন", "historical_text_pdf",
            f"{historical_filename_word}-historical-research.pdf",
            "ঐতিহাসিক শব্দ গবেষণা প্রতিবেদন", historical_word.strip(), "Bengali", "Deep Research",
            historical_sections, historical_sources,
        )
        if st.button("📚 Library-তে সংরক্ষণ করুন", key="historical_text_save_library"):
            add_to_research_library({
                "kind": "Historical Text Research", "word": historical_word.strip(),
                "title": "ঐতিহাসিক শব্দ গবেষণা প্রতিবেদন", "language": "Bengali", "mode": "Deep Research",
                "filename": f"{historical_filename_word}-historical-research.pdf",
                "sections": [[str(heading), str(content)] for heading, content in historical_sections if content],
                "sources": [{"title": str(item.get("title", "")), "url": str(item.get("url", ""))} for item in historical_sources],
            })
            st.toast("ঐতিহাসিক গবেষণাটি Research Library-তে সংরক্ষিত হয়েছে।")
            st.rerun()

with st.expander("## 2 · English Word Analysis & Etymology — ইংরেজি শব্দ বিশ্লেষণ", expanded=True):
    st.markdown("**English words are fully supported too.** Enter an English word to explore its meaning, morphology, origin, PIE roots, historical usage and related language families. The same Quick, Standard and Deep Research modes apply.")
    st.caption("You can also explore English historical texts, corpus frequency, semantic evolution, literature, word networks and multilingual comparisons in the research tools below.")
    with st.form("english-word-search", clear_on_submit=False):
        english_word = st.text_input("Enter an English word / ইংরেজি শব্দ লিখুন", placeholder="e.g. light, hope, language, mother", max_chars=80)
        english_submitted = st.form_submit_button("Analyse English Word  →", type="primary", use_container_width=True)
    if english_submitted:
        if not english_word.strip():
            st.warning("Please enter an English word.")
        else:
            st.session_state.pop("english_word_analysis_pdf", None)
            st.session_state.pop("english_word_analysis_pdf_filename", None)
            st.session_state.pop("english_word_analysis_pdf_error", None)
            with st.spinner("Quick dictionary analysis…" if research_mode == "Quick" else "Researching English etymology and historical sources…"):
                try:
                    st.session_state["english_word_analysis"] = analyze(english_word.strip(), "English", research_mode)
                    st.session_state.pop("english_analysis_error", None)
                except RuntimeError as exc:
                    st.session_state.pop("english_word_analysis", None)
                    st.session_state["english_analysis_error"] = str(exc)
    if st.session_state.get("english_analysis_error"):
        st.error(st.session_state["english_analysis_error"])
    render_analysis("english_word_analysis", "English Word Analysis", "English")
    with st.expander("📜 English Historical Text Explorer", expanded=False):
        st.write("Search Old, Middle, Early Modern and Modern English texts, historical dictionary quotations, digitised books and academic corpora. It aims for 8–15 distinct occurrences when evidence permits; it will not invent examples to fill the target. Web search is not an exhaustive corpus search.")
        render_corpus_sources("English")
        with st.form("english-historical-text-explorer-form", clear_on_submit=False):
            english_historical_word = st.text_input("English word to trace historically", placeholder="e.g. light, nice, awful", max_chars=80)
            english_historical_submit = st.form_submit_button("Search historical English texts", type="primary", use_container_width=True)
        if english_historical_submit:
            if not english_historical_word.strip():
                st.warning("Please enter an English word.")
            else:
                st.session_state.pop("english_historical_text_pdf", None)
                st.session_state.pop("english_historical_text_pdf_filename", None)
                st.session_state.pop("english_historical_text_pdf_error", None)
                with st.spinner("Searching historical English texts and scholarly resources…"):
                    try:
                        st.session_state["english_historical_text_result"] = explore_historical_text(english_historical_word.strip(), "English")
                        st.session_state.pop("english_historical_text_error", None)
                    except RuntimeError as exc:
                        st.session_state.pop("english_historical_text_result", None)
                        st.session_state["english_historical_text_error"] = str(exc)
        if st.session_state.get("english_historical_text_error"):
            st.error(st.session_state["english_historical_text_error"])
        if st.session_state.get("english_historical_text_result"):
            english_historical_data, english_historical_sources = st.session_state["english_historical_text_result"]
            st.markdown("### Historical timeline")
            with st.container(border=True):
                st.caption("Earliest to latest, using only dated occurrences returned in the research. This is a summary of the findings, not additional evidence.")
                timeline_text = english_historical_data.get("timeline") or "There is not enough traceable dated evidence to build a reliable timeline for this search."
                st.markdown(timeline_text)
            st.markdown("### Detailed historical evidence")
            with st.container(border=True):
                st.markdown("#### Verifiable historical occurrences")
                st.markdown(english_historical_data.get("findings") or "No verifiable occurrence was returned.")
            with st.expander("Search coverage and limitations"):
                st.markdown(english_historical_data.get("search_scope") or "Search coverage was not specified.")
                if english_historical_data.get("limitations"):
                    st.markdown(english_historical_data["limitations"])
            if english_historical_data.get("no_result_note"):
                st.info(english_historical_data["no_result_note"])
            if english_historical_data.get("unverified_leads"):
                with st.expander("Leads requiring further verification"):
                    st.markdown(english_historical_data["unverified_leads"])
            render_historical_source_audit(english_historical_data, english_historical_sources, "English")
            english_historical_sections = [
                ("Historical timeline", english_historical_data.get("timeline", "")),
                ("Verifiable historical occurrences", english_historical_data.get("findings", "")),
                ("Search coverage", english_historical_data.get("search_scope", "")),
                ("Leads requiring further verification", english_historical_data.get("unverified_leads", "")),
                ("Limitations", english_historical_data.get("limitations", "")),
            ]
            english_historical_filename_word = re.sub(r"[^\w-]+", "-", english_historical_word.strip()).strip("-") or "word"
            render_pdf_export(
                "Create historical research PDF", "english_historical_text_pdf",
                f"{english_historical_filename_word}-historical-research.pdf",
                "Historical Word Research Report", english_historical_word.strip(), "English", "Deep Research",
                english_historical_sections, english_historical_sources,
            )
            if st.button("📚 Save to Research Library", key="english_historical_text_save_library"):
                add_to_research_library({
                    "kind": "Historical Text Research", "word": english_historical_word.strip(),
                    "title": "Historical Word Research Report", "language": "English", "mode": "Deep Research",
                    "filename": f"{english_historical_filename_word}-historical-research.pdf",
                    "sections": [[str(heading), str(content)] for heading, content in english_historical_sections if content],
                    "sources": [{"title": str(item.get("title", "")), "url": str(item.get("url", ""))} for item in english_historical_sources],
                })
                st.toast("Historical research saved to your Research Library.")
                st.rerun()



def fetch_leipzig_json(path: str, params: dict | None = None):
    """Fetch public Leipzig Corpora Collection data without caching."""
    base = "https://api.wortschatz-leipzig.de/ws"
    response = requests.get(
        f"{base}{path}",
        params=params or {},
        headers={"Accept": "application/json", "User-Agent": "BanglaWordAnalysis/1.0 (research interface)"},
        timeout=(10, 35),
    )
    response.raise_for_status()
    return response.json()


def _corpus_records(payload):
    """Normalize the Leipzig available-corpora response across API response shapes."""
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict):
        records = None
        for key in ("corpora", "availableCorpora", "corpus", "items", "data", "results"):
            if isinstance(payload.get(key), list):
                records = payload[key]
                break
        if records is None:
            records = []
            for value in payload.values():
                if isinstance(value, list):
                    records = value
                    break
    else:
        records = []
    normalized = []
    for item in records:
        if isinstance(item, str):
            normalized.append({"name": item, "label": item})
        elif isinstance(item, dict):
            name = next((item.get(k) for k in ("name", "corpusName", "corpus", "id", "value") if isinstance(item.get(k), str)), None)
            if name:
                normalized.append({"name": name, "label": str(item.get("description") or item.get("title") or name)})
    unique = {}
    for item in normalized:
        unique[item["name"]] = item
    return list(unique.values())


def _render_corpus_payload(payload, title):
    st.markdown(f"#### {title}")
    if isinstance(payload, dict):
        preferred = ("frequency", "count", "rank", "frequencyClass", "sentences", "result", "results", "word", "wordform")
        shown = False
        for key in preferred:
            if key in payload:
                st.write(f"**{key}:**")
                value = payload[key]
                if isinstance(value, (dict, list)):
                    st.json(value)
                else:
                    st.write(value)
                shown = True
        if not shown:
            st.json(payload)
    elif isinstance(payload, list):
        if not payload:
            st.info("এই corpus-এ প্রদর্শনের মতো ফল পাওয়া যায়নি।")
        else:
            for item in payload[:12]:
                if isinstance(item, (dict, list)):
                    st.json(item)
                else:
                    st.write(item)
    else:
        st.write(payload)


def render_corpus_frequency_research():
    with st.expander("📊 Corpus & Frequency Research — করপাসে শব্দের ব্যবহার ও frequency", expanded=False):
        st.write(
            "বাস্তব ডিজিটাল text corpus-এ শব্দটি কতবার পাওয়া যায়, কোন বাক্যে ব্যবহৃত হয়েছে "
            "এবং কোন শব্দ তার আশেপাশে আসে—তা অনুসন্ধান করুন। এটি AI-অনুমান নয়; নির্বাচিত corpus-এর "
            "নিজস্ব পরিসংখ্যান।"
        )
        st.caption(
            "Data provider: Leipzig Corpora Collection (Universität Leipzig). Corpus-এর সময়কাল, "
            "ধরন ও আকার অনুযায়ী frequency বদলায়। একটি corpus-এর সংখ্যা সমগ্র ভাষার মোট ব্যবহার নয়।"
        )
        with st.form("corpus_frequency_form", clear_on_submit=False):
            corpus_language = st.radio("গবেষণার ভাষা / Language", ["Bengali", "English"], horizontal=True, key="corpus_language")
            corpus_word = st.text_input(
                "যে শব্দটি খুঁজবেন / Word to investigate",
                max_chars=80,
                placeholder="যেমন: আলো / মানুষ অথবা light / change",
                key="corpus_frequency_word",
            )
            corpus_submit = st.form_submit_button("করপাসে অনুসন্ধান করুন / Search corpus", type="primary", use_container_width=True)

        if corpus_submit:
            if not corpus_word.strip():
                st.warning("অনুগ্রহ করে একটি শব্দ লিখুন। / Please enter a word.")
            else:
                try:
                    with st.spinner("Leipzig corpus তালিকা ও শব্দের তথ্য আনা হচ্ছে…"):
                        available = _corpus_records(fetch_leipzig_json("/corpora/availableCorpora"))
                    lang_prefixes = ("ben", "ben_", "bn") if corpus_language == "Bengali" else ("eng", "eng_")
                    candidates = [
                        item for item in available
                        if item["name"].lower().startswith(lang_prefixes)
                    ]
                    if not candidates:
                        candidates = [
                            item for item in available
                            if corpus_language.lower() in (item["name"] + " " + item["label"]).lower()
                        ]
                    if not candidates:
                        raise RuntimeError(
                            "Leipzig API থেকে এই ভাষার corpus নাম শনাক্ত করা যায়নি। API-এর corpus তালিকা বা ভাষার কোড বদলে থাকতে পারে।"
                        )
                    st.session_state["corpus_frequency_candidates"] = candidates
                    st.session_state["corpus_frequency_query"] = (corpus_word.strip(), corpus_language)
                    st.session_state.pop("corpus_frequency_error", None)
                    st.session_state.pop("corpus_frequency_result", None)
                except Exception as exc:
                    st.session_state.pop("corpus_frequency_result", None)
                    st.session_state["corpus_frequency_error"] = str(exc)

        if st.session_state.get("corpus_frequency_error"):
            st.error("Corpus query could not be completed: " + st.session_state["corpus_frequency_error"])

        candidates = st.session_state.get("corpus_frequency_candidates", [])
        query = st.session_state.get("corpus_frequency_query")
        if candidates and query:
            word, language = query
            labels = [f'{item["name"]} — {item["label"]}' for item in candidates]
            selected_label = st.selectbox(
                "কোন corpus ব্যবহার করবেন? / Select a corpus",
                labels,
                key="corpus_frequency_selected",
                help="প্রতিটি corpus-এর সময়কাল ও text source আলাদা হতে পারে। সম্ভব হলে news, web বা mixed corpus-এর মধ্যে উপযুক্তটি বেছে নিন।",
            )
            selected = candidates[labels.index(selected_label)]["name"]
            if st.button("নির্বাচিত corpus-এ শব্দটি বিশ্লেষণ করুন", key="run_corpus_frequency"):
                try:
                    with st.spinner("Frequency, concordance examples and neighbouring words সংগ্রহ করা হচ্ছে…"):
                        result = {
                            "corpus": selected,
                            "word": word,
                            "frequency": fetch_leipzig_json(f"/words/{selected}/word/{requests.utils.quote(word, safe='')}", {"limit": 10}),
                            "sentences": fetch_leipzig_json(f"/sentences/{selected}/sentences/{requests.utils.quote(word, safe='')}", {"limit": 10}),
                            "left": fetch_leipzig_json(f"/cooccurrences/{selected}/leftcooccurrences/{requests.utils.quote(word, safe='')}", {"limit": 10}),
                            "right": fetch_leipzig_json(f"/cooccurrences/{selected}/rightcooccurrences/{requests.utils.quote(word, safe='')}", {"limit": 10}),
                        }
                    st.session_state["corpus_frequency_result"] = result
                    st.session_state.pop("corpus_frequency_error", None)
                except Exception as exc:
                    st.session_state.pop("corpus_frequency_result", None)
                    st.session_state["corpus_frequency_error"] = str(exc)
            result = st.session_state.get("corpus_frequency_result")
            if result and result.get("word") == word and result.get("corpus") == selected:
                st.markdown(f"### {result['word']} — {result['corpus']}")
                _render_corpus_payload(result["frequency"], "Word frequency and rank")
                _render_corpus_payload(result["sentences"], "Corpus sentence examples")
                with st.expander("Neighbouring words / সহপ্রয়োগ"):
                    _render_corpus_payload(result["left"], "Words immediately to the left")
                    _render_corpus_payload(result["right"], "Words immediately to the right")
                st.info(
                    "Interpretation: ফলাফলটি কেবল নির্বাচিত corpus-এর মধ্যে এই বানান/word-form-এর উপস্থিতি দেখায়। "
                    "Inflected forms, spelling variants, homographs, OCR errors এবং corpus composition-এর কারণে "
                    "মোট frequency বা অর্থভিত্তিক ব্যবহার আলাদা হতে পারে।"
                )
                if st.button("এই corpus গবেষণা Research Library-তে সংরক্ষণ করুন", key="save_corpus_frequency"):
                    sections = [
                        ("Corpus frequency", json.dumps(result["frequency"], ensure_ascii=False, indent=2)),
                        ("Sentence examples", json.dumps(result["sentences"], ensure_ascii=False, indent=2)),
                        ("Left co-occurrences", json.dumps(result["left"], ensure_ascii=False, indent=2)),
                        ("Right co-occurrences", json.dumps(result["right"], ensure_ascii=False, indent=2)),
                        ("Method and limitations", "Leipzig Corpora Collection API; exact queried word form; corpus-specific counts only; no claim of whole-language frequency."),
                    ]
                    add_to_research_library({
                        "kind": "Corpus & Frequency Research",
                        "word": result["word"],
                        "title": f'Corpus research: {result["word"]}',
                        "language": language,
                        "mode": "Live corpus query",
                        "sections": [[heading, content] for heading, content in sections],
                        "sources": [
                            {"title": "Leipzig Corpora Collection REST API", "url": "https://api.wortschatz-leipzig.de/ws/swagger-ui/index.html"},
                            {"title": "Leipzig Corpora Collection statistics", "url": "https://cls.wortschatz-leipzig.de/en"},
                        ],
                    })
                    st.success("Corpus report saved to Research Library.")

        st.markdown("**Other corpus resources / অতিরিক্ত করপাসের প্রবেশদ্বার**")
        st.markdown(
            "- [CIIL / LDC-IL Bengali Gold Standard Raw Text Corpus](https://oap.ciil.org/products) — catalogue entry; access and licensing conditions may apply.\n"
            "- [English-Corpora.org](https://www.english-corpora.org/) — large English corpora; some access and reuse conditions apply.\n"
            "- [Leipzig Corpora Collection](https://cls.wortschatz-leipzig.de/en) — language and corpus statistics."
        )
        st.caption(
            "The live query uses the Leipzig API only. Other links are research entry points, not additional live data feeds. "
            "No frequency result is generated when the API cannot provide one."
        )



def research_word_network(word: str, language: str):
    """Build a cautious, sourced word-family network as structured data."""
    api_key = st.secrets["GEMINI_API_KEY"]
    language_name = "Bengali" if language == "Bengali" else "English"
    prompt = f"""Create a cautious linguistic word-family and concept network centred on the {language_name} word “{word}”.
Use Google Search grounding and return JSON only.
Create 5–10 nodes including the queried word. Each node must have: id (short unique ASCII identifier), label (word or concept), language, relation_note (brief explanation), confidence (Established, Probable, Debated, Speculative, or Unverified).
Create 4–12 edges. Each edge must have: source (node id), target (node id), relation (choose only: Derived from, Inherited cognate, Borrowed from, Semantic association, Compound/inflection, Similar sound only, Uncertain hypothesis), explanation, confidence (same labels).
Critical rules: never infer cognacy from sound resemblance alone; do not invent reconstructed roots or unattested forms; distinguish borrowing from inheritance; semantic association is not etymological kinship; mark disputed links Debated or Unverified; include contradictory evidence or explain why a proposed link is uncertain. Every node and edge must be linguistically relevant. Include the central word as node id "central". If reliable related words cannot be found, return fewer nodes and edges rather than padding.
Also return a short methodology string and a limitations string. JSON schema: nodes array of objects (id,label,language,relation_note,confidence), edges array of objects (source,target,relation,explanation,confidence), methodology string, limitations string. Write explanations in {language_name}."""
    schema = {
        "type": "object",
        "properties": {
            "nodes": {"type": "array", "items": {"type": "object", "properties": {
                "id": {"type": "string"}, "label": {"type": "string"}, "language": {"type": "string"},
                "relation_note": {"type": "string"}, "confidence": {"type": "string"}
            }, "required": ["id", "label", "language", "relation_note", "confidence"]}},
            "edges": {"type": "array", "items": {"type": "object", "properties": {
                "source": {"type": "string"}, "target": {"type": "string"}, "relation": {"type": "string"},
                "explanation": {"type": "string"}, "confidence": {"type": "string"}
            }, "required": ["source", "target", "relation", "explanation", "confidence"]}},
            "methodology": {"type": "string"}, "limitations": {"type": "string"}
        },
        "required": ["nodes", "edges", "methodology", "limitations"]
    }
    response = requests.post(
        API_URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={"model": MODEL, "input": prompt, "tools": [{"type": "google_search"}],
              "generation_config": {"thinking_level": "low"},
              "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}},
        timeout=180,
    )
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("The word network response could not be read.") from exc
    if not response.ok:
        error = result.get("error", {})
        raise RuntimeError(error.get("message", f"Network research failed ({response.status_code})"))
    output_text, sources = "", []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") == "text":
                output_text += block.get("text", "")
                for annotation in block.get("annotations", []):
                    url = annotation.get("url")
                    if annotation.get("type") == "url_citation" and isinstance(url, str):
                        sources.append({"url": url, "title": annotation.get("title") or urlparse(url).netloc})
    if not output_text:
        output_text = result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The word network data was not valid JSON.") from exc
    return data, list({item["url"]: item for item in sources}.values())


def render_word_family_network():
    with st.expander("🕸️ Word Family & Concept Network — শব্দ-পরিবার ও ধারণার মানচিত্র", expanded=False):
        st.write("একটি শব্দের সঙ্গে যুক্ত উৎপন্ন শব্দ, cognates, loanwords ও অর্থগত সম্পর্ককে আলাদা রঙের রেখায় দেখুন।")
        with st.form("word_family_network_form", clear_on_submit=False):
            network_language = st.radio("ভাষা / Language", ["Bengali", "English"], horizontal=True, key="network_language")
            network_word = st.text_input("মূল শব্দ / Central word", max_chars=80, placeholder="যেমন: আলো / light", key="network_word")
            network_submit = st.form_submit_button("শব্দ-সম্পর্কের মানচিত্র তৈরি করুন", type="primary", use_container_width=True)
        if network_submit:
            if not network_word.strip():
                st.warning("একটি শব্দ লিখুন। / Please enter a word.")
            else:
                try:
                    with st.spinner("শব্দের সম্পর্ক ও ঐতিহাসিক সূত্র অনুসন্ধান করা হচ্ছে…"):
                        data, sources = research_word_network(network_word.strip(), network_language)
                    st.session_state["word_family_network_result"] = (network_word.strip(), network_language, data, sources)
                    st.session_state.pop("word_family_network_error", None)
                except Exception as exc:
                    st.session_state.pop("word_family_network_result", None)
                    st.session_state["word_family_network_error"] = str(exc)
        if st.session_state.get("word_family_network_error"):
            st.error(st.session_state["word_family_network_error"])
        saved = st.session_state.get("word_family_network_result")
        if saved:
            word, language, data, sources = saved
            nodes = data.get("nodes", []) if isinstance(data.get("nodes"), list) else []
            edges = data.get("edges", []) if isinstance(data.get("edges"), list) else []
            node_by_id = {str(n.get("id")): n for n in nodes if isinstance(n, dict) and n.get("id") and n.get("label")}
            valid_edges = [e for e in edges if isinstance(e, dict) and e.get("source") in node_by_id and e.get("target") in node_by_id]
            if node_by_id:
                palette = {"central": "#f3d28b", "Established": "#d9ead3", "Probable": "#d9eaf7", "Debated": "#fce5cd", "Speculative": "#eadcf8", "Unverified": "#eeeeee"}
                dot = ["digraph WordNetwork {", 'graph [rankdir="LR", bgcolor="transparent", pad="0.25", nodesep="0.45", ranksep="0.8"];', 'node [shape="box", style="rounded,filled", color="#8b9aaa", fontname="Arial", fontsize="11", margin="0.14,0.09"];', 'edge [fontname="Arial", fontsize="9", color="#718096", arrowsize="0.7"];']
                for node_id, node in node_by_id.items():
                    label = str(node.get("label", "")).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
                    note = str(node.get("relation_note", "")).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
                    confidence = str(node.get("confidence", "Unverified"))
                    fill = palette.get(confidence, "#eeeeee")
                    dot.append(f'"{node_id}" [label="{label}\\n{confidence}", fillcolor="{fill}", tooltip="{note}"];')
                for edge in valid_edges:
                    relation = str(edge.get("relation", "Uncertain")).replace('"', "'")
                    confidence = str(edge.get("confidence", "Unverified"))
                    style = "solid" if confidence in ("Established", "Probable") else "dashed"
                    edge_confidence = str(edge.get("confidence", "Unverified"))
                    edge_label = f"{relation}\\n{edge_confidence}"
                    dot.append(f'"{edge["source"]}" -> "{edge["target"]}" [label="{edge_label}", style="{style}"];')
                dot.append("}")
                st.graphviz_chart("\n".join(dot), use_container_width=True)
                st.caption("Solid lines: Established/Probable. Dashed lines: Debated, Speculative or Unverified. Node colour indicates confidence; the legend below explains it.")
                st.markdown("**সম্পর্কের ব্যাখ্যা / Relationship details**")
                for index, edge in enumerate(valid_edges, 1):
                    left = node_by_id[edge["source"]]["label"]
                    right = node_by_id[edge["target"]]["label"]
                    st.markdown(f"**{index}. {left} → {right}** · {edge.get('relation', 'Uncertain')} · *{edge.get('confidence', 'Unverified')}*")
                    st.write(edge.get("explanation", ""))
                st.markdown("**Confidence legend**")
                st.write("Established = well-supported; Probable = supported but not conclusive; Debated = scholarly disagreement; Speculative = tentative proposal; Unverified = not adequately checked.")
            else:
                st.info("বিশ্বস্ত সম্পর্কের পর্যাপ্ত তথ্য পাওয়া যায়নি; তাই মানচিত্র তৈরি করা হয়নি।")
            st.markdown("**Methodology**")
            st.write(data.get("methodology", ""))
            st.markdown("**Limitations and unresolved questions**")
            st.write(data.get("limitations", ""))
            if sources:
                st.markdown("**Research sources**")
                for source in sources:
                    st.markdown(f"- [{source.get('title') or source['url']}]({source['url']})")
            if st.button("এই word network Research Library-তে সংরক্ষণ করুন", key="network_save_library"):
                add_to_research_library({
                    "kind": "Word Family & Concept Network", "word": word,
                    "title": f"Word family network: {word}", "language": language,
                    "mode": "Comparative linguistic research",
                    "sections": [
                        ["Nodes", json.dumps(nodes, ensure_ascii=False, indent=2)],
                        ["Edges", json.dumps(valid_edges, ensure_ascii=False, indent=2)],
                        ["Methodology", data.get("methodology", "")],
                        ["Limitations", data.get("limitations", "")]
                    ],
                    "sources": [{"title": str(x.get("title", "")), "url": str(x.get("url", ""))} for x in sources],
                })
                st.success("Word network saved to Research Library.")



def research_semantic_evolution(word: str, language: str):
    """Research dated changes in a word's sense using grounded web search."""
    api_key = st.secrets["GEMINI_API_KEY"]
    language_name = "Bengali" if language == "Bengali" else "English"
    prompt = f"""Investigate the semantic history of the exact {language_name} word “{word}”.
Use Google Search grounding. Return only JSON matching the schema.
Focus on how the word's MEANING changed, not merely a list of appearances or its etymology.
Find dated, traceable evidence for distinct senses across historical periods when possible. Prioritise historical dictionaries, scholarly etymological dictionaries, digitised primary texts, academic corpora and scholarly publications. For Bengali, investigate documented stages and sources relevant to Bengali; do not assume Sanskrit derivation without evidence. For English, consult accessible historical dictionary entries and historical text collections.
Return 2–10 chronological sense stages only when evidence supports them. Each stage: date_or_period (retain c., circa, uncertain or range exactly), sense (concise meaning in {language_name}), change_type (choose: semantic narrowing, semantic broadening, metaphorical extension, metonymic extension, pejoration, amelioration, borrowing-related shift, continuity, uncertain), context (short explanation), quotation (short exact quotation only if a source directly displays it; otherwise empty), work_or_source (title/author or dictionary), dating_basis (publication date, manuscript date, composition date or dictionary attestation—distinguish them), evidence_class (primary text, historical dictionary, scholarly study, corpus, secondary source, unverified lead), source_url (exact URL).
Do not invent quotations, dates, authors, pages, manuscript readings or URLs. Do not treat a first known surviving attestation as the date the word originated. Distinguish date of composition from date of surviving manuscript/edition. Do not force a linear evolution if meanings coexisted. If evidence is sparse, return fewer stages and explain.
Also return current_senses (string), interpretation (string), research_gaps (string), limitations (string). Every source_url must be an actual source URL; the UI will separately check whether it appears in Google Search citations. Write explanations in {language_name}."""
    schema = {
        "type": "object",
        "properties": {
            "stages": {"type": "array", "items": {"type": "object", "properties": {
                "date_or_period": {"type": "string"}, "sense": {"type": "string"},
                "change_type": {"type": "string"}, "context": {"type": "string"},
                "quotation": {"type": "string"}, "work_or_source": {"type": "string"},
                "dating_basis": {"type": "string"}, "evidence_class": {"type": "string"},
                "source_url": {"type": "string"}
            }, "required": ["date_or_period", "sense", "change_type", "context", "quotation", "work_or_source", "dating_basis", "evidence_class", "source_url"]}},
            "current_senses": {"type": "string"}, "interpretation": {"type": "string"},
            "research_gaps": {"type": "string"}, "limitations": {"type": "string"}
        },
        "required": ["stages", "current_senses", "interpretation", "research_gaps", "limitations"]
    }
    response = requests.post(
        API_URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={"model": MODEL, "input": prompt, "tools": [{"type": "google_search"}],
              "generation_config": {"thinking_level": "medium"},
              "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}},
        timeout=(20, 240),
    )
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Semantic evolution response could not be read.") from exc
    if not response.ok:
        error = result.get("error", {})
        raise RuntimeError(error.get("message", f"Research request failed ({response.status_code})"))
    output_text, sources = "", []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") == "text":
                output_text += block.get("text", "")
                for annotation in block.get("annotations", []):
                    url = annotation.get("url")
                    if annotation.get("type") == "url_citation" and isinstance(url, str):
                        sources.append({"url": url, "title": annotation.get("title") or urlparse(url).netloc})
    if not output_text:
        output_text = result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Semantic evolution result was not valid JSON.") from exc
    unique_sources = {item["url"].rstrip("/"): item for item in sources}
    return data, list(unique_sources.values())


def render_semantic_evolution_explorer():
    with st.expander("🕰️ Semantic Evolution Explorer — শব্দার্থের ঐতিহাসিক বিবর্তন", expanded=False):
        st.write(
            "একটি শব্দের অর্থ বিভিন্ন যুগে কীভাবে বদলেছে, কোন অর্থ পাশাপাশি টিকে ছিল, "
            "এবং কোন পরিবর্তনের পক্ষে কী ধরনের ঐতিহাসিক প্রমাণ আছে—তা অনুসন্ধান করুন।"
        )
        st.caption(
            "এটি বিদ্যমান Historical Text Explorer-এর বিকল্প নয়: এখানে মূল লক্ষ্য অর্থের পরিবর্তন। "
            "প্রথম পাওয়া লিখিত উদাহরণ শব্দটির প্রকৃত জন্মতারিখ প্রমাণ করে না।"
        )
        with st.form("semantic_evolution_form", clear_on_submit=False):
            semantic_language = st.radio("ভাষা / Language", ["Bengali", "English"], horizontal=True, key="semantic_evolution_language")
            semantic_word = st.text_input("শব্দ / Word", max_chars=80, placeholder="যেমন: আলো / light", key="semantic_evolution_word")
            semantic_submit = st.form_submit_button("শব্দার্থের বিবর্তন অনুসন্ধান করুন", type="primary", use_container_width=True)
        if semantic_submit:
            if not semantic_word.strip():
                st.warning("একটি শব্দ লিখুন। / Please enter a word.")
            else:
                try:
                    with st.spinner("ঐতিহাসিক অর্থ, তারিখ ও উৎস যাচাই করে অনুসন্ধান চলছে…"):
                        data, sources = research_semantic_evolution(semantic_word.strip(), semantic_language)
                    st.session_state["semantic_evolution_result"] = (semantic_word.strip(), semantic_language, data, sources)
                    st.session_state.pop("semantic_evolution_error", None)
                except Exception as exc:
                    st.session_state.pop("semantic_evolution_result", None)
                    st.session_state["semantic_evolution_error"] = str(exc)
        if st.session_state.get("semantic_evolution_error"):
            st.error(st.session_state["semantic_evolution_error"])
        saved = st.session_state.get("semantic_evolution_result")
        if saved:
            word, language, data, sources = saved
            stages = data.get("stages", []) if isinstance(data.get("stages"), list) else []
            citation_urls = {x.get("url", "").rstrip("/") for x in sources if x.get("url")}
            st.markdown(f"### {word} — Semantic history")
            if stages:
                for index, stage in enumerate(stages, 1):
                    st.markdown(f"#### {index}. {stage.get('date_or_period', 'Date uncertain')} · {stage.get('sense', '')}")
                    st.caption(f"{stage.get('change_type', 'Change type uncertain')} · {stage.get('evidence_class', 'Evidence class unspecified')}")
                    st.write(stage.get("context", ""))
                    if stage.get("quotation"):
                        st.markdown("> " + str(stage["quotation"]))
                    st.write(
                        f"**Work/source:** {stage.get('work_or_source', 'Not specified')}  \n"
                        f"**Dating basis:** {stage.get('dating_basis', 'Not specified')}"
                    )
                    url = str(stage.get("source_url", "")).strip()
                    if url.startswith(("https://", "http://")):
                        st.markdown(f"[Open source]({url})")
                        if url.rstrip("/") in citation_urls:
                            st.caption("URL appears in this search's Google Search citation list; this is not independent proof of the quotation.")
                        else:
                            st.warning("This URL was not found in the Google Search citation list returned for this search. Treat this stage as requiring verification.")
                    else:
                        st.warning("No usable source URL supplied; this stage needs verification.")
            else:
                st.info("যাচাইযোগ্য dated semantic stages পাওয়া যায়নি। এটি নিজেই একটি গুরুত্বপূর্ণ research gap।")
            st.markdown("**Current senses / বর্তমান অর্থ**")
            st.write(data.get("current_senses", ""))
            st.markdown("**Interpretation / অর্থ-পরিবর্তনের ব্যাখ্যা**")
            st.write(data.get("interpretation", ""))
            st.markdown("**Research gaps / আরও কী জানা প্রয়োজন**")
            st.write(data.get("research_gaps", ""))
            st.markdown("**Limitations / সীমাবদ্ধতা**")
            st.write(data.get("limitations", ""))
            if sources:
                with st.expander("Google Search citations returned"):
                    for source in sources:
                        st.markdown(f"- [{source.get('title') or source['url']}]({source['url']})")
            if st.button("এই Semantic Evolution report Research Library-তে সংরক্ষণ করুন", key="semantic_evolution_save"):
                report_sections = [
                    ["Chronological semantic stages", json.dumps(stages, ensure_ascii=False, indent=2)],
                    ["Current senses", data.get("current_senses", "")],
                    ["Interpretation", data.get("interpretation", "")],
                    ["Research gaps", data.get("research_gaps", "")],
                    ["Limitations", data.get("limitations", "")],
                ]
                add_to_research_library({
                    "kind": "Semantic Evolution Research", "word": word,
                    "title": f"Semantic evolution: {word}", "language": language,
                    "mode": "Grounded semantic history",
                    "sections": report_sections,
                    "sources": sources,
                })
                st.success("Semantic evolution report saved to Research Library.")


render_expression_explorer()

render_word_comparison()
render_research_notebook()

render_corpus_frequency_research()

render_word_family_network()


def research_literary_usage(word: str, language: str, genre: str):
    """Find literary/cultural uses with grounded citations and careful edition dating."""
    api_key = st.secrets["GEMINI_API_KEY"]
    language_name = "Bengali" if language == "Bengali" else "English"
    genre_scope = genre if genre != "All genres" else "poetry, fiction, drama, essays, songs, folklore, religious/philosophical texts and newspapers"
    prompt = f"""Research the literary and cultural use of the exact {language_name} word “{word}”.
Focus on {genre_scope}. Use Google Search grounding. Return JSON only.
Find up to 8 distinct, independently traceable examples from different works, authors, periods or genres where evidence genuinely supports them. Fewer examples are better than fabricated or repetitive ones.
For each occurrence provide: period (date/range as documented), author, work_title, genre, exact_excerpt (short exact excerpt only if it is visible in a reliable source; otherwise empty string), surrounding_context (explain the sense without pretending to quote), word_form (exact spelling as shown in source, including historical spelling), sense_in_context, publication_or_edition_date, composition_or_performance_date (if known; otherwise say unknown), source_type (primary text, scholarly edition, digital archive, catalogue, secondary study, unverified lead), source_title, source_url, verification_note.
Prioritise digitised primary texts, scholarly editions, university libraries, national libraries, reputable literary archives, critical editions and academic studies. For Bengali include relevant genres and periods such as medieval poetry, Mangal-kavya, Vaishnava/Shakta literature, folk traditions, early prose, modern poetry/fiction/drama and songs where relevant. For English include Old/Middle/Early Modern/Modern English where relevant, plus poetry, drama, fiction, essays and folk texts.
Do not invent a quotation, page number, stanza, author attribution, title, date or URL. Do not reproduce long copyrighted passages; exact excerpts should be brief (max 20 words each) and only when the source page itself displays the wording. Clearly distinguish composition date, first publication, edition date and manuscript date. A catalogue record proves a work/item exists, not that it contains this word. A secondary discussion is not a primary occurrence. If you cannot verify the exact word in a source, place it in unverified_leads instead of verified_examples.
Also return cultural_patterns (brief synthesis), research_gaps, limitations, and unverified_leads (array with lead, reason, source_url). Write explanatory text in {language_name}."""
    schema = {
        "type": "object",
        "properties": {
            "verified_examples": {"type": "array", "items": {"type": "object", "properties": {
                "period": {"type": "string"}, "author": {"type": "string"}, "work_title": {"type": "string"},
                "genre": {"type": "string"}, "exact_excerpt": {"type": "string"}, "surrounding_context": {"type": "string"},
                "word_form": {"type": "string"}, "sense_in_context": {"type": "string"},
                "publication_or_edition_date": {"type": "string"}, "composition_or_performance_date": {"type": "string"},
                "source_type": {"type": "string"}, "source_title": {"type": "string"},
                "source_url": {"type": "string"}, "verification_note": {"type": "string"}
            }, "required": ["period", "author", "work_title", "genre", "exact_excerpt", "surrounding_context", "word_form", "sense_in_context", "publication_or_edition_date", "composition_or_performance_date", "source_type", "source_title", "source_url", "verification_note"]}},
            "cultural_patterns": {"type": "string"}, "research_gaps": {"type": "string"},
            "limitations": {"type": "string"},
            "unverified_leads": {"type": "array", "items": {"type": "object", "properties": {
                "lead": {"type": "string"}, "reason": {"type": "string"}, "source_url": {"type": "string"}
            }, "required": ["lead", "reason", "source_url"]}}
        },
        "required": ["verified_examples", "cultural_patterns", "research_gaps", "limitations", "unverified_leads"]
    }
    response = requests.post(
        API_URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={"model": MODEL, "input": prompt, "tools": [{"type": "google_search"}],
              "generation_config": {"thinking_level": "medium"},
              "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}},
        timeout=(20, 240),
    )
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Literary research response could not be read.") from exc
    if not response.ok:
        error = result.get("error", {})
        raise RuntimeError(error.get("message", f"Research request failed ({response.status_code})"))
    output_text, sources = "", []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") == "text":
                output_text += block.get("text", "")
                for annotation in block.get("annotations", []):
                    url = annotation.get("url")
                    if annotation.get("type") == "url_citation" and isinstance(url, str):
                        sources.append({"url": url, "title": annotation.get("title") or urlparse(url).netloc})
    if not output_text:
        output_text = result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Literary research result was not valid JSON.") from exc
    unique_sources = {item["url"].rstrip("/"): item for item in sources}
    return data, list(unique_sources.values())


def render_literary_cultural_usage_explorer():
    with st.expander("📚 Literature & Cultural Usage Explorer — সাহিত্য ও সংস্কৃতিতে শব্দের ব্যবহার", expanded=False):
        st.write(
            "বাংলা ও ইংরেজি সাহিত্য, কবিতা, নাটক, কথাসাহিত্য, গান, লোকসাহিত্য ও ঐতিহাসিক লেখায় "
            "একটি শব্দ কীভাবে ব্যবহৃত হয়েছে—উৎস-সহ উদাহরণ অনুসন্ধান করুন।"
        )
        st.caption(
            "এটি word occurrence research। কোনো গ্রন্থের catalogue entry-কে শব্দটির উপস্থিতির প্রমাণ ধরা হবে না; "
            "রচনার সময়, প্রথম প্রকাশ, ব্যবহৃত সংস্করণ ও পাণ্ডুলিপির তারিখ আলাদা করে দেখানো হবে।"
        )
        with st.form("literary_cultural_usage_form", clear_on_submit=False):
            literary_language = st.radio("ভাষা / Language", ["Bengali", "English"], horizontal=True, key="literary_language")
            literary_word = st.text_input("শব্দ / Word", max_chars=80, placeholder="যেমন: আলো / light", key="literary_word")
            literary_genre = st.selectbox(
                "সাহিত্যধারা / Genre",
                ["All genres", "Poetry", "Fiction and short stories", "Drama", "Songs and folk literature", "Essays and philosophy", "Religious and historical texts"],
                key="literary_genre",
            )
            literary_submit = st.form_submit_button("সাহিত্যিক ব্যবহার অনুসন্ধান করুন", type="primary", use_container_width=True)
        if literary_submit:
            if not literary_word.strip():
                st.warning("একটি শব্দ লিখুন। / Please enter a word.")
            else:
                try:
                    with st.spinner("সাহিত্যিক গ্রন্থ, ডিজিটাল আর্কাইভ ও গবেষণা-সূত্র অনুসন্ধান চলছে…"):
                        data, sources = research_literary_usage(literary_word.strip(), literary_language, literary_genre)
                    st.session_state["literary_usage_result"] = (literary_word.strip(), literary_language, literary_genre, data, sources)
                    st.session_state.pop("literary_usage_error", None)
                except Exception as exc:
                    st.session_state.pop("literary_usage_result", None)
                    st.session_state["literary_usage_error"] = str(exc)
        if st.session_state.get("literary_usage_error"):
            st.error(st.session_state["literary_usage_error"])
        saved = st.session_state.get("literary_usage_result")
        if saved:
            word, language, genre, data, sources = saved
            examples = data.get("verified_examples", []) if isinstance(data.get("verified_examples"), list) else []
            citation_urls = {x.get("url", "").rstrip("/") for x in sources if x.get("url")}
            st.markdown(f"### {word} — Literary and cultural occurrences")
            if examples:
                for index, item in enumerate(examples, 1):
                    st.markdown(f"#### {index}. {item.get('work_title', 'Untitled work')} · {item.get('period', 'Date uncertain')}")
                    st.caption(f"{item.get('author', 'Author not identified')} · {item.get('genre', genre)} · {item.get('source_type', 'Source type unspecified')}")
                    st.markdown(f"**Word form:** {item.get('word_form', word)}")
                    st.markdown(f"**Sense in context:** {item.get('sense_in_context', '')}")
                    if item.get("exact_excerpt"):
                        st.markdown("> " + str(item["exact_excerpt"]))
                    else:
                        st.caption("No exact quotation supplied; context is a research summary, not a quotation.")
                    st.write(f"**Composition/performance:** {item.get('composition_or_performance_date', 'Unknown')}  \n**Publication/edition:** {item.get('publication_or_edition_date', 'Unknown')}")
                    st.write(item.get("surrounding_context", ""))
                    st.write(f"**Verification note:** {item.get('verification_note', '')}")
                    url = str(item.get("source_url", "")).strip()
                    if url.startswith(("https://", "http://")):
                        st.markdown(f"[{item.get('source_title') or 'Open source'}]({url})")
                        if url.rstrip("/") in citation_urls:
                            st.caption("URL appears in this search's Google Search citations; exact wording still requires checking in the source.")
                        else:
                            st.warning("This URL did not appear in the search citation list. Treat this occurrence as needing independent verification.")
                    else:
                        st.warning("No source URL supplied; independent verification is required.")
            else:
                st.info("এই অনুসন্ধানে যথেষ্ট traceable literary occurrences পাওয়া যায়নি।")
            st.markdown("**Cultural patterns / সাংস্কৃতিক প্রবণতা**")
            st.write(data.get("cultural_patterns", ""))
            st.markdown("**Research gaps / গবেষণার ঘাটতি**")
            st.write(data.get("research_gaps", ""))
            st.markdown("**Limitations / সীমাবদ্ধতা**")
            st.write(data.get("limitations", ""))
            leads = data.get("unverified_leads", [])
            if leads:
                with st.expander("Unverified leads — আরও যাচাই প্রয়োজন"):
                    for lead in leads:
                        st.markdown(f"- **{lead.get('lead', '')}** — {lead.get('reason', '')}")
                        if lead.get("source_url", "").startswith(("https://", "http://")):
                            st.markdown(f"  [Open lead]({lead['source_url']})")
            if sources:
                with st.expander("Google Search citations returned"):
                    for source in sources:
                        st.markdown(f"- [{source.get('title') or source['url']}]({source['url']})")
            if st.button("এই Literature & Cultural Usage report Research Library-তে সংরক্ষণ করুন", key="literary_usage_save"):
                report_sections = [
                    ["Literary occurrences", json.dumps(examples, ensure_ascii=False, indent=2)],
                    ["Cultural patterns", data.get("cultural_patterns", "")],
                    ["Research gaps", data.get("research_gaps", "")],
                    ["Limitations", data.get("limitations", "")],
                    ["Unverified leads", json.dumps(leads, ensure_ascii=False, indent=2)],
                ]
                add_to_research_library({
                    "kind": "Literature & Cultural Usage Research", "word": word,
                    "title": f"Literature and cultural usage: {word}", "language": language,
                    "mode": "Grounded literary research",
                    "sections": report_sections,
                    "sources": sources,
                })
                st.success("Literary usage report saved to Research Library.")


render_semantic_evolution_explorer()


COMPARATIVE_LANGUAGES = [
    "Bengali", "English", "Sanskrit", "Pali", "Prakrit", "Apabhramsha",
    "Hindi", "Persian", "Arabic", "Greek", "Latin", "Old English",
    "Middle English", "Proto-Indo-European (reconstructed)", "Tamil",
    "Telugu", "Malayalam", "Kannada", "Austroasiatic language (specify)",
    "Tibeto-Burman language (specify)", "Other / specify",
]


def research_multilingual_comparison(entries: list):
    """Compare words across named languages without presuming a shared origin."""
    api_key = st.secrets["GEMINI_API_KEY"]
    entry_lines = "\n".join(f"{i+1}. {item['language']}: “{item['word']}”" for i, item in enumerate(entries))
    prompt = f"""Conduct a comparative-historical linguistic investigation of these exact word forms:
{entry_lines}

Use Google Search grounding and return JSON only.
For EACH supplied word, report its attested meaning(s), grammatical/morphological information, documented etymology or origin proposal, earliest reliable evidence you can identify, and evidence limitations. Preserve original scripts; provide transliteration only where useful. Never invent unattested forms, dates, page numbers, dictionary entries, reconstructed roots or quotations. Mark reconstructed forms with an asterisk and identify them explicitly as reconstructions; do not present a reconstruction as an attested word. If an origin cannot be established, say unknown or disputed.

For EVERY relevant pair, classify the relationship using exactly one of:
Inherited cognates; Direct borrowing; Indirect borrowing; Contact influence; Shared ancestor proposed but unproven; Semantic parallel only; Similar sound only; No established relationship; Insufficient evidence.
Explain the evidence and confidence (Established, Probable, Debated, Speculative, Unverified). Sound resemblance or similar meaning alone never establishes cognacy. For proposed sound correspondences, state whether they are regular and supported by multiple examples or only a one-word resemblance. Distinguish language-family relationship from borrowing and from universal/typological similarity. Do not assume Austroasiatic, Dravidian, Tibeto-Burman or other macro-family proposals are established if scholarship disputes them. Clearly distinguish attested language forms from reconstructed proto-forms.

Return:
- word_profiles array: one object per input with word, language, meaning, morphology, origin_status, origin_explanation, earliest_evidence, evidence_limitations.
- comparisons array: pair_a (input number), pair_b (input number), relationship, confidence, evidence, sound_correspondence, semantic_relationship.
- overall_conclusion string.
- research_gaps string.
- methodology string.
Each pair_a and pair_b must be the 1-based input numbers, not word strings. Compare only pairs with a meaningful evidence-based question; fewer pairs are acceptable. Write explanatory text in clear English, while preserving all source-language forms/scripts."""
    schema = {
        "type": "object",
        "properties": {
            "word_profiles": {"type": "array", "items": {"type": "object", "properties": {
                "word": {"type": "string"}, "language": {"type": "string"}, "meaning": {"type": "string"},
                "morphology": {"type": "string"}, "origin_status": {"type": "string"},
                "origin_explanation": {"type": "string"}, "earliest_evidence": {"type": "string"},
                "evidence_limitations": {"type": "string"}
            }, "required": ["word", "language", "meaning", "morphology", "origin_status", "origin_explanation", "earliest_evidence", "evidence_limitations"]}},
            "comparisons": {"type": "array", "items": {"type": "object", "properties": {
                "pair_a": {"type": "integer"}, "pair_b": {"type": "integer"},
                "relationship": {"type": "string"}, "confidence": {"type": "string"},
                "evidence": {"type": "string"}, "sound_correspondence": {"type": "string"},
                "semantic_relationship": {"type": "string"}
            }, "required": ["pair_a", "pair_b", "relationship", "confidence", "evidence", "sound_correspondence", "semantic_relationship"]}},
            "overall_conclusion": {"type": "string"}, "research_gaps": {"type": "string"},
            "methodology": {"type": "string"}
        },
        "required": ["word_profiles", "comparisons", "overall_conclusion", "research_gaps", "methodology"]
    }
    response = requests.post(
        API_URL,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        json={"model": MODEL, "input": prompt, "tools": [{"type": "google_search"}],
              "generation_config": {"thinking_level": "medium"},
              "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}},
        timeout=(20, 300),
    )
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("Comparative research response could not be read.") from exc
    if not response.ok:
        error = result.get("error", {})
        raise RuntimeError(error.get("message", f"Comparative research failed ({response.status_code})"))
    output_text, sources = "", []
    for step in result.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") == "text":
                output_text += block.get("text", "")
                for annotation in block.get("annotations", []):
                    url = annotation.get("url")
                    if annotation.get("type") == "url_citation" and isinstance(url, str):
                        sources.append({"url": url, "title": annotation.get("title") or urlparse(url).netloc})
    if not output_text:
        output_text = result.get("output_text", "")
    output_text = output_text.strip()
    if output_text.startswith("```"):
        output_text = output_text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output_text)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Comparative research result was not valid structured JSON.") from exc
    unique_sources = {item["url"].rstrip("/"): item for item in sources}
    return data, list(unique_sources.values())


def render_multilingual_comparative_lab():
    with st.expander("🌍 Comparative Linguistic Research Lab — বহুভাষিক তুলনামূলক ভাষাতত্ত্ব", expanded=False):
        st.write(
            "২–৪টি ভাষার শব্দ পাশাপাশি রেখে অর্থ, গঠন, সম্ভাব্য উৎস, ধ্বনি-সাদৃশ্য ও ঐতিহাসিক সম্পর্ক পরীক্ষা করুন। "
            "এটি আগের Compare Two Words-এর বিস্তৃত, বহু-ভাষিক গবেষণা সংস্করণ।"
        )
        st.warning(
            "সতর্কতা: একই রকম শোনালেই শব্দ দুটি cognate নয়। নিয়মিত ধ্বনি-সামঞ্জস্য, ঐতিহাসিক প্রমাণ "
            "এবং ভাষাতাত্ত্বিক বিশ্লেষণ ছাড়া সাধারণ মিলকে আত্মীয়তা বলা হবে না।"
        )
        with st.form("multilingual_comparative_lab_form", clear_on_submit=False):
            entries = []
            for index in range(4):
                st.markdown(f"**শব্দ {index + 1}**")
                col_word, col_language = st.columns([1, 1])
                with col_word:
                    word = st.text_input(
                        f"Word {index + 1}", max_chars=80,
                        placeholder="শব্দ লিখুন" if index < 2 else "ঐচ্ছিক",
                        key=f"multi_compare_word_{index}",
                    )
                with col_language:
                    language = st.selectbox(
                        f"Language {index + 1}", COMPARATIVE_LANGUAGES,
                        index=0 if index == 0 else (1 if index == 1 else 0),
                        key=f"multi_compare_language_{index}",
                    )
                entries.append({"word": word.strip(), "language": language})
            comparison_submit = st.form_submit_button(
                "তুলনামূলক ভাষাতাত্ত্বিক গবেষণা শুরু করুন",
                type="primary", use_container_width=True,
            )
        if comparison_submit:
            selected = [item for item in entries if item["word"]]
            if len(selected) < 2:
                st.warning("কমপক্ষে দুটি শব্দ ও তাদের ভাষা লিখুন।")
            elif len({(x["language"], x["word"].casefold()) for x in selected}) != len(selected):
                st.warning("একই ভাষার একই শব্দ একাধিকবার দেওয়া হয়েছে।")
            else:
                try:
                    with st.spinner("বিভিন্ন ভাষার অভিধান, ঐতিহাসিক সূত্র ও তুলনামূলক গবেষণা যাচাই চলছে…"):
                        data, sources = research_multilingual_comparison(selected)
                    st.session_state["multilingual_comparison_result"] = (selected, data, sources)
                    st.session_state.pop("multilingual_comparison_error", None)
                except Exception as exc:
                    st.session_state.pop("multilingual_comparison_result", None)
                    st.session_state["multilingual_comparison_error"] = str(exc)
        if st.session_state.get("multilingual_comparison_error"):
            st.error(st.session_state["multilingual_comparison_error"])
        saved = st.session_state.get("multilingual_comparison_result")
        if saved:
            selected, data, sources = saved
            profiles = data.get("word_profiles", []) if isinstance(data.get("word_profiles"), list) else []
            comparisons = data.get("comparisons", []) if isinstance(data.get("comparisons"), list) else []
            st.markdown("### Word profiles — শব্দ-পরিচিতি")
            for index, profile in enumerate(profiles):
                with st.container(border=True):
                    st.markdown(f"**{profile.get('word', selected[index]['word'] if index < len(selected) else '')}** · {profile.get('language', '')}")
                    st.write(f"**Meaning:** {profile.get('meaning', '')}")
                    st.write(f"**Morphology:** {profile.get('morphology', '')}")
                    st.write(f"**Origin status:** {profile.get('origin_status', '')}")
                    st.write(profile.get("origin_explanation", ""))
                    st.write(f"**Earliest evidence:** {profile.get('earliest_evidence', '')}")
                    st.caption(profile.get("evidence_limitations", ""))
            st.markdown("### Pairwise historical relationships — পারস্পরিক সম্পর্ক")
            if comparisons:
                for item in comparisons:
                    a = item.get("pair_a")
                    b = item.get("pair_b")
                    if not isinstance(a, int) or not isinstance(b, int) or not (1 <= a <= len(selected) and 1 <= b <= len(selected)) or a == b:
                        continue
                    left, right = selected[a - 1], selected[b - 1]
                    with st.container(border=True):
                        st.markdown(f"**{left['word']} ({left['language']}) ↔ {right['word']} ({right['language']})**")
                        st.markdown(f"**Relationship:** {item.get('relationship', 'Unclassified')} · **Confidence:** {item.get('confidence', 'Unverified')}")
                        st.write(item.get("evidence", ""))
                        st.write(f"**Sound correspondence:** {item.get('sound_correspondence', '')}")
                        st.write(f"**Semantic relationship:** {item.get('semantic_relationship', '')}")
            else:
                st.info("এই শব্দগুলির মধ্যে প্রতিষ্ঠিত pairwise সম্পর্কের যথেষ্ট প্রমাণ পাওয়া যায়নি।")
            st.markdown("### Overall conclusion")
            st.write(data.get("overall_conclusion", ""))
            st.markdown("### Research gaps")
            st.write(data.get("research_gaps", ""))
            st.markdown("### Methodology")
            st.write(data.get("methodology", ""))
            if sources:
                st.markdown("### Search citations")
                for source in sources:
                    st.markdown(f"- [{source.get('title') or source['url']}]({source['url']})")
            if st.button("এই Comparative Linguistic report Research Library-তে সংরক্ষণ করুন", key="multi_compare_save"):
                sections = [
                    ["Word profiles", json.dumps(profiles, ensure_ascii=False, indent=2)],
                    ["Pairwise relationships", json.dumps(comparisons, ensure_ascii=False, indent=2)],
                    ["Overall conclusion", data.get("overall_conclusion", "")],
                    ["Research gaps", data.get("research_gaps", "")],
                    ["Methodology", data.get("methodology", "")],
                ]
                label = " ↔ ".join(f"{x['word']} ({x['language']})" for x in selected)
                add_to_research_library({
                    "kind": "Comparative Linguistic Research", "word": label,
                    "title": f"Comparative linguistic research: {label}",
                    "language": "Multilingual", "mode": "Grounded comparative-historical linguistics",
                    "sections": sections, "sources": sources,
                })
                st.success("Comparative linguistic report saved to Research Library.")


render_literary_cultural_usage_explorer()

render_multilingual_comparative_lab()


def render_hypothesis_builder():
    with st.expander("🧪 Research Notebook & Hypothesis Builder — গবেষণা-অনুমান নির্মাণ", expanded=False):
        st.write(
            "নিজের ভাষাতাত্ত্বিক অনুমানকে পরীক্ষাযোগ্য গবেষণা-প্রস্তাবে রূপ দিন। "
            "সমর্থনকারী প্রমাণের পাশাপাশি বিরুদ্ধ-প্রমাণ, বিকল্প ব্যাখ্যা এবং কীভাবে অনুমানটি পরীক্ষা করা যাবে—সব লিখে রাখুন।"
        )
        st.info(
            "এখানে সংরক্ষিত hypothesis আপনার গবেষণা-নোট, প্রতিষ্ঠিত সত্য নয়। "
            "নিজের confidence rating-ও প্রমাণের মানের বিকল্প নয়।"
        )
        with st.form("linguistic_hypothesis_builder_form", clear_on_submit=False):
            hypothesis_title = st.text_input("Hypothesis title / শিরোনাম", max_chars=140)
            hypothesis_language = st.selectbox(
                "Research language / ভাষা",
                ["Bengali", "English", "Multilingual", "Other"],
                key="hypothesis_language",
            )
            hypothesis_statement = st.text_area(
                "Hypothesis / আপনার অনুমান",
                height=110,
                placeholder="যেমন: দুটি শব্দের মধ্যে ঐতিহাসিক ধার-সম্পর্ক থাকতে পারে—কোন প্রমাণে এই ধারণা?",
            )
            research_question = st.text_area(
                "Research question / কী যাচাই করতে চান?",
                height=80,
                placeholder="কোন নির্দিষ্ট প্রশ্নের উত্তর খুঁজছেন?",
            )
            supporting_evidence = st.text_area(
                "Supporting evidence / সমর্থনকারী প্রমাণ",
                height=120,
                placeholder="উৎস, উদ্ধৃতি, ধ্বনি-সামঞ্জস্য, তারিখ, পৃষ্ঠা বা পর্যবেক্ষণ লিখুন।",
            )
            counter_evidence = st.text_area(
                "Counter-evidence / বিরুদ্ধ-প্রমাণ ও আপত্তি",
                height=120,
                placeholder="কোন তথ্য আপনার অনুমানের বিরুদ্ধে যায়? বিকল্প ব্যাখ্যা কী?",
            )
            alternative_explanations = st.text_area(
                "Alternative explanations / বিকল্প ব্যাখ্যা",
                height=90,
            )
            test_predictions = st.text_area(
                "Testable predictions / কী পাওয়া গেলে অনুমানটি সমর্থিত বা দুর্বল হবে?",
                height=90,
            )
            source_urls_text = st.text_area(
                "Source URLs / তথ্যসূত্রের লিংক (প্রতি লাইনে একটি)",
                height=90,
                placeholder="https://...",
            )
            col_status, col_confidence = st.columns(2)
            with col_status:
                hypothesis_status = st.selectbox(
                    "Research status",
                    ["Not tested", "Under investigation", "Provisionally supported", "Challenged", "Rejected", "Inconclusive"],
                )
            with col_confidence:
                hypothesis_confidence = st.selectbox(
                    "Your current confidence",
                    ["Very low", "Low", "Moderate", "High", "Not assessed"],
                    index=4,
                )
            hypothesis_submit = st.form_submit_button(
                "Hypothesis Research Library-তে সংরক্ষণ করুন",
                type="primary",
                use_container_width=True,
            )
        if hypothesis_submit:
            if not hypothesis_title.strip() or not hypothesis_statement.strip() or not research_question.strip():
                st.warning("শিরোনাম, hypothesis এবং research question—এই তিনটি পূরণ করুন।")
            else:
                source_urls = []
                invalid_urls = []
                for raw_url in source_urls_text.splitlines():
                    url = raw_url.strip()
                    if not url:
                        continue
                    if urlparse(url).scheme in ("http", "https") and urlparse(url).netloc:
                        source_urls.append({"title": urlparse(url).netloc, "url": url})
                    else:
                        invalid_urls.append(url)
                if invalid_urls:
                    st.warning("কিছু লিংক বাদ দেওয়া হয়েছে, কারণ সেগুলি পূর্ণ http/https URL নয়: " + ", ".join(invalid_urls))
                sections = [
                    ["Hypothesis", hypothesis_statement.strip()],
                    ["Research question", research_question.strip()],
                    ["Supporting evidence", supporting_evidence.strip() or "Not yet recorded."],
                    ["Counter-evidence and objections", counter_evidence.strip() or "Not yet recorded."],
                    ["Alternative explanations", alternative_explanations.strip() or "Not yet recorded."],
                    ["Testable predictions", test_predictions.strip() or "Not yet recorded."],
                    ["Research status", hypothesis_status],
                    ["Researcher's current confidence", hypothesis_confidence],
                ]
                add_to_research_library({
                    "kind": "Research Hypothesis",
                    "word": hypothesis_title.strip(),
                    "title": hypothesis_title.strip(),
                    "language": hypothesis_language,
                    "mode": "Hypothesis notebook",
                    "sections": sections,
                    "sources": source_urls,
                })
                st.success("Hypothesis Research Library-তে সংরক্ষিত হয়েছে।")
                st.caption("JSON backup ডাউনলোড করে রাখলে পরবর্তী session-এও এটি ফিরিয়ে আনতে পারবেন।")
        hypothesis_items = [
            item for item in st.session_state.get("research_library", [])
            if item.get("kind") == "Research Hypothesis"
        ]
        if hypothesis_items:
            st.markdown("#### Saved hypotheses / সংরক্ষিত অনুমান")
            for item in reversed(hypothesis_items):
                with st.container(border=True):
                    st.markdown(f"**{item.get('title') or item.get('word', 'Untitled hypothesis')}**")
                    st.caption(f"{item.get('language', '')} · {item.get('saved_at', '')}")
                    for heading, content in item.get("sections", []):
                        if heading in ("Hypothesis", "Research question", "Research status", "Researcher's current confidence"):
                            st.write(f"**{heading}:** {content}")
                    st.caption("সম্পূর্ণ নোট, বিরুদ্ধ-প্রমাণ ও সূত্র Research Library-তে পাওয়া যাবে।")


render_hypothesis_builder()


def render_academic_report_studio():
    library = st.session_state.setdefault("research_library", [])
    with st.expander("🎓 Research Quality & Academic Report Studio — গবেষণার মান ও একাডেমিক প্রতিবেদন", expanded=False):
        st.write(
            "Research Library-তে সংরক্ষিত একাধিক বিশ্লেষণ, ঐতিহাসিক পাঠ-অনুসন্ধান, সাহিত্যিক উদাহরণ, "
            "তুলনামূলক ভাষাতত্ত্ব ও hypothesis একত্র করে একটি সমন্বিত গবেষণা-প্রতিবেদন তৈরি করুন।"
        )
        st.info(
            "এই Studio সংরক্ষিত ফলাফল একত্র করে; নিজে থেকে বিরোধ মেটায় না বা কোনো hypothesis-কে সত্যে উন্নীত করে না। "
            "আপনার synthesis, মতভেদ ও গবেষণার সীমাবদ্ধতা আলাদা করে যোগ করুন।"
        )
        if not library:
            st.warning("প্রথমে বিভিন্ন গবেষণার ফল Research Library-তে সংরক্ষণ করুন।")
            return

        labels = [
            f"{item.get('title') or item.get('word', 'Research')} · {item.get('kind', 'Research')} · {item.get('saved_at', '')[:16]} · #{index + 1}"
            for index, item in enumerate(library)
        ]
        with st.form("academic_report_studio_form", clear_on_submit=False):
            chosen_labels = st.multiselect(
                "একত্র করতে চান এমন সংরক্ষিত গবেষণা নির্বাচন করুন",
                options=labels,
                default=[],
                help="দুই বা তার বেশি প্রতিবেদন নির্বাচন করলে তুলনামূলক প্রতিবেদন সবচেয়ে কার্যকর হবে।",
            )
            report_title = st.text_input("Report title / প্রতিবেদনের শিরোনাম", value="Comparative Linguistic Research Report")
            research_synthesis = st.text_area(
                "Your synthesis / আপনার সমন্বিত বিশ্লেষণ",
                height=130,
                placeholder="বিভিন্ন প্রতিবেদনের মধ্যে কোন বিষয়গুলি মেলে? কোন সিদ্ধান্তগুলি সবচেয়ে শক্ত প্রমাণে দাঁড়িয়ে?",
            )
            conflicting_findings = st.text_area(
                "Conflicting findings / পরস্পরবিরোধী ব্যাখ্যা",
                height=120,
                placeholder="কোন উৎস বা গবেষণা ভিন্ন ব্যাখ্যা দিচ্ছে? কোন তথ্যের ভিত্তিতে মতভেদ?",
            )
            evidence_gaps = st.text_area(
                "Evidence gaps & limitations / প্রমাণের ঘাটতি ও সীমাবদ্ধতা",
                height=110,
                placeholder="কোন প্রাথমিক পাঠ, অভিধান, পাণ্ডুলিপি বা ধ্বনিগত তথ্য এখনও প্রয়োজন?",
            )
            next_steps = st.text_area(
                "Further research plan / পরবর্তী গবেষণার পরিকল্পনা",
                height=90,
                placeholder="পরবর্তী ধাপে কী যাচাই বা সংগ্রহ করবেন?",
            )
            report_language = st.selectbox(
                "PDF language and script support",
                ["Bengali (বাংলা font)", "English (Latin font)"],
                help="বাংলা নির্বাচন করলে বাংলা TTF font ব্যবহার হবে। English নির্বাচন করলে Latin font ব্যবহৃত হবে।",
            )
            make_report = st.form_submit_button(
                "সমন্বিত গবেষণা প্রতিবেদন প্রস্তুত করুন",
                type="primary",
                use_container_width=True,
            )

        if make_report:
            if len(chosen_labels) < 1:
                st.warning("কমপক্ষে একটি সংরক্ষিত গবেষণা নির্বাচন করুন।")
            elif not report_title.strip():
                st.warning("প্রতিবেদনের শিরোনাম লিখুন।")
            else:
                selected_indices = [labels.index(label) for label in chosen_labels]
                selected_items = [library[index] for index in selected_indices]
                combined_sections = [
                    ["Executive summary / সারসংক্ষেপ", research_synthesis.strip() or "গবেষক এখনও নিজস্ব সারসংক্ষেপ যোগ করেননি।"],
                    ["Conflicting findings / মতভেদ", conflicting_findings.strip() or "নির্বাচিত নোটে আলাদা করে মতভেদ নথিভুক্ত করা হয়নি; মূল প্রতিবেদনগুলি পাশাপাশি পড়ুন।"],
                    ["Evidence gaps / প্রমাণের ঘাটতি", evidence_gaps.strip() or "গবেষক এখনও নির্দিষ্ট গবেষণা-ঘাটতি যোগ করেননি।"],
                    ["Further research plan / পরবর্তী পরিকল্পনা", next_steps.strip() or "পরবর্তী গবেষণার পরিকল্পনা এখনও যোগ করা হয়নি।"],
                ]
                combined_sources = []
                seen_urls = set()
                inventory_lines = []
                for index, item in enumerate(selected_items, 1):
                    inventory_lines.append(
                        f"{index}. {item.get('title') or item.get('word', 'Research')} | "
                        f"Type: {item.get('kind', 'Research')} | Language: {item.get('language', '')} | "
                        f"Saved: {item.get('saved_at', 'date not recorded')}"
                    )
                    combined_sections.append([
                        f"Study {index}: {item.get('title') or item.get('word', 'Research')}",
                        f"Research type: {item.get('kind', 'Research')}\n"
                        f"Language: {item.get('language', '')}\n"
                        f"Research mode: {item.get('mode', '')}\n"
                        f"Saved: {item.get('saved_at', '')}",
                    ])
                    for heading, content in item.get("sections", []):
                        if content:
                            combined_sections.append([f"Study {index} — {heading}", str(content)])
                    for source in item.get("sources", []):
                        url = str(source.get("url", "")).strip()
                        parsed = urlparse(url)
                        if parsed.scheme in ("http", "https") and parsed.netloc and url.rstrip("/") not in seen_urls:
                            seen_urls.add(url.rstrip("/"))
                            combined_sources.append({
                                "title": source.get("title") or parsed.netloc,
                                "url": url,
                            })
                combined_sections.insert(0, [
                    "Selected research inventory / নির্বাচিত গবেষণার তালিকা",
                    "\n".join(inventory_lines),
                ])
                combined_sections.extend([
                    ["Evidence and interpretation policy / প্রমাণ মূল্যায়নের নীতি",
                     "এই প্রতিবেদন নির্বাচিত Research Library নোটের সংকলন। উৎসের URL থাকা মানেই সংশ্লিষ্ট দাবি প্রমাণিত নয়। "
                     "প্রাথমিক পাঠ, scholarly edition, dictionary quotation, catalogue এবং secondary discussion-এর প্রমাণমূল্য আলাদা। "
                     "অনিশ্চিত তারিখ, reconstructed form এবং unverified lead-কে নিশ্চিত তথ্য হিসেবে ব্যবহার করা যাবে না."],
                    ["Research quality checklist / গবেষণার মান যাচাই",
                     "- প্রতিটি ঐতিহাসিক দাবির পাশে নির্দিষ্ট উৎস আছে কি?\n"
                     "- উদ্ধৃতি মূল পাঠ বা নির্ভরযোগ্য scholarly edition-এ মিলিয়ে দেখা হয়েছে কি?\n"
                     "- composition date, manuscript date ও publication/edition date আলাদা করা হয়েছে কি?\n"
                     "- cognacy দাবি করলে নিয়মিত sound correspondence ও একাধিক তুলনামূলক উদাহরণ আছে কি?\n"
                     "- বিকল্প ব্যাখ্যা ও counter-evidence বিবেচনা করা হয়েছে কি?\n"
                     "- hypothesis-কে established finding থেকে আলাদা রাখা হয়েছে কি?"],
                ])
                pdf_language = "Bengali" if report_language.startswith("Bengali") else "English"
                st.session_state["academic_report_sections"] = combined_sections
                st.session_state["academic_report_sources"] = combined_sources
                st.session_state["academic_report_title"] = report_title.strip()
                st.session_state["academic_report_word"] = " + ".join(
                    str(item.get("word", "Research")) for item in selected_items
                )
                st.session_state["academic_report_language"] = pdf_language
                st.session_state["academic_report_id"] = "|".join(str(item.get("id", "")) for item in selected_items)
                st.session_state.pop("academic_report_pdf", None)
                st.session_state.pop("academic_report_error", None)
                st.success(
                    f"{len(selected_items)}টি গবেষণা একত্র করা হয়েছে; {len(combined_sources)}টি স্বতন্ত্র source URL সংগ্রহ করা হয়েছে। "
                    "এখন PDF তৈরি করতে নিচের বোতাম ব্যবহার করুন।"
                )

        sections = st.session_state.get("academic_report_sections")
        if sections:
            st.markdown("#### Report preview / প্রতিবেদনের পূর্বরূপ")
            st.caption(
                f"{st.session_state.get('academic_report_title', '')} · "
                f"{len(sections)}টি section · {len(st.session_state.get('academic_report_sources', []))}টি source URL"
            )
            for heading, content in sections[:8]:
                with st.expander(heading, expanded=False):
                    st.markdown(content)
            if len(sections) > 8:
                st.caption(f"আরও {len(sections) - 8}টি section PDF-এ অন্তর্ভুক্ত হবে।")
            if st.button("সম্পূর্ণ Academic PDF তৈরি করুন", key="academic_report_make_pdf", type="primary"):
                with st.spinner("সমন্বিত একাডেমিক PDF তৈরি হচ্ছে…"):
                    try:
                        st.session_state["academic_report_pdf"] = build_research_pdf(
                            st.session_state["academic_report_title"],
                            st.session_state["academic_report_word"],
                            st.session_state["academic_report_language"],
                            "Compiled research report",
                            sections,
                            st.session_state.get("academic_report_sources", []),
                        )
                        st.session_state.pop("academic_report_error", None)
                    except Exception as exc:
                        st.session_state.pop("academic_report_pdf", None)
                        st.session_state["academic_report_error"] = str(exc)
            if st.session_state.get("academic_report_error"):
                st.error(st.session_state["academic_report_error"])
            if st.session_state.get("academic_report_pdf"):
                st.download_button(
                    "Academic Research PDF ডাউনলোড করুন",
                    data=st.session_state["academic_report_pdf"],
                    file_name="academic-linguistic-research-report.pdf",
                    mime="application/pdf",
                    key="academic_report_download_pdf",
                )


render_academic_report_studio()

render_language_explorer(st, requests, API_URL, MODEL, add_to_research_library)
render_linguistic_intelligence_lab(st, requests, API_URL, MODEL, add_to_research_library)
render_comparative_linguistics_atlas(st, requests, API_URL, MODEL, add_to_research_library)
render_historical_evidence_lab(st, requests, API_URL, MODEL, add_to_research_library)
