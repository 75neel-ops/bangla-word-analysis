import json
from urllib.parse import urlparse


def _s():
    return {"type": "string"}


def _research(st, requests, api_url, model, language, prompt, schema):
    try:
        key = st.secrets["GEMINI_API_KEY"]
    except Exception as exc:
        raise RuntimeError("GEMINI_API_KEY is missing from Streamlit Secrets.") from exc
    instruction = (
        "Act as a careful historical linguist and archival research assistant. Use Google Search grounding. "
        "Return only JSON matching the supplied schema. Never invent quotations, dates, manuscript shelfmarks, "
        "catalogue identifiers, dictionary entries, page numbers, URLs or source contents. Distinguish composition "
        "date, manuscript-copy date, first-print date and modern-edition date. Distinguish direct inspection of a "
        "primary text from a catalogue record, dictionary quotation, scholarly discussion and search-result lead. "
        "A URL citation is not proof that the linked text was inspected. Label uncertainty explicitly, preserve "
        "approximate dates, and say when evidence cannot be established. Prefer institutional catalogues, critical "
        "editions, historical dictionaries and peer-reviewed scholarship. Explain in " + language + ".\n\n" + prompt
    )
    response = requests.post(
        api_url,
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        json={
            "model": model,
            "input": instruction,
            "tools": [{"type": "google_search"}],
            "generation_config": {"thinking_level": "medium"},
            "response_format": {"type": "text", "mime_type": "application/json", "schema": schema},
        },
        timeout=(20, 240),
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("The research service returned an unreadable response.") from exc
    if not response.ok:
        raise RuntimeError(payload.get("error", {}).get("message", "Research request failed."))
    output, sources = "", []
    for step in payload.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") != "text":
                continue
            output += block.get("text", "")
            for ann in block.get("annotations", []):
                url = ann.get("url")
                if ann.get("type") == "url_citation" and isinstance(url, str):
                    sources.append({"url": url, "title": ann.get("title") or urlparse(url).netloc})
    if not output:
        output = payload.get("output_text", "")
    output = output.strip()
    if output.startswith("```"):
        output = output.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The research response was not valid structured JSON.") from exc
    unique = {item["url"].rstrip("/"): item for item in sources}
    return data, list(unique.values())


def _item_schema(properties, required):
    return {
        "type": "object",
        "properties": {key: _s() for key in properties},
        "required": required,
    }


ATTESTATION = {
    "type": "object",
    "properties": {
        "overview": _s(),
        "records": {"type": "array", "items": _item_schema(
            ["form", "language_or_dialect", "work_or_record", "attributed_author",
             "date_claimed", "date_type", "dating_basis", "passage_or_description",
             "contextual_meaning", "evidence_class", "source_title", "source_url",
             "locator", "confidence", "limitations"],
            ["form", "language_or_dialect", "work_or_record", "attributed_author",
             "date_claimed", "date_type", "dating_basis", "passage_or_description",
             "contextual_meaning", "evidence_class", "source_title", "source_url",
             "locator", "confidence", "limitations"]
        )},
        "date_cautions": _s(), "coverage": _s(), "research_gaps": _s(),
    },
    "required": ["overview", "records", "date_cautions", "coverage", "research_gaps"],
}

DICTIONARIES = {
    "type": "object",
    "properties": {
        "overview": _s(),
        "entries": {"type": "array", "items": _item_schema(
            ["dictionary_or_source", "edition_or_date", "headword", "definition",
             "etymology_statement", "earliest_date_claimed", "quotation_or_example",
             "evidence_basis", "source_url", "agreement_or_difference", "confidence"],
            ["dictionary_or_source", "edition_or_date", "headword", "definition",
             "etymology_statement", "earliest_date_claimed", "quotation_or_example",
             "evidence_basis", "source_url", "agreement_or_difference", "confidence"]
        )},
        "comparison": _s(), "unresolved_questions": _s(), "research_gaps": _s(),
    },
    "required": ["overview", "entries", "comparison", "unresolved_questions", "research_gaps"],
}

CATALOGUE = {
    "type": "object",
    "properties": {
        "overview": _s(),
        "records": {"type": "array", "items": _item_schema(
            ["repository_or_collection", "institution", "record_title", "shelfmark_or_id",
             "language_or_script", "material_or_format", "catalogue_date", "copy_or_creation_date",
             "description", "access_or_digitisation", "catalogue_url", "evidence_status",
             "confidence", "limitations"],
            ["repository_or_collection", "institution", "record_title", "shelfmark_or_id",
             "language_or_script", "material_or_format", "catalogue_date", "copy_or_creation_date",
             "description", "access_or_digitisation", "catalogue_url", "evidence_status",
             "confidence", "limitations"]
        )},
        "search_strategy": _s(), "cautions": _s(), "research_gaps": _s(),
    },
    "required": ["overview", "records", "search_strategy", "cautions", "research_gaps"],
}

CONFLICTS = {
    "type": "object",
    "properties": {
        "question_under_review": _s(), "overall_assessment": _s(),
        "claims": {"type": "array", "items": _item_schema(
            ["claim", "source_or_scholar", "source_type", "date_or_position",
             "supporting_evidence", "counter_evidence", "source_url", "confidence"],
            ["claim", "source_or_scholar", "source_type", "date_or_position",
             "supporting_evidence", "counter_evidence", "source_url", "confidence"]
        )},
        "why_sources_differ": _s(), "what_can_be_concluded": _s(),
        "what_cannot_yet_be_concluded": _s(), "next_verification_steps": _s(),
    },
    "required": ["question_under_review", "overall_assessment", "claims",
                 "why_sources_differ", "what_can_be_concluded",
                 "what_cannot_yet_be_concluded", "next_verification_steps"],
}


def _render_records(st, records, fields, empty_message):
    if not records:
        st.info(empty_message)
        return
    for index, item in enumerate(records, 1):
        title = item.get("work_or_record") or item.get("dictionary_or_source") or item.get("record_title") or item.get("claim") or f"Record {index}"
        with st.container(border=True):
            st.markdown(f"**{index}. {title}**")
            for key, label in fields:
                value = item.get(key, "")
                if value:
                    st.markdown(f"**{label}:** {value}")
            url = item.get("source_url") or item.get("catalogue_url")
            if url and urlparse(url).scheme in ("http", "https"):
                st.markdown(f"[Open source record]({url})")


def render_historical_evidence_lab(st, requests, api_url, model, add_to_library):
    with st.expander("🏛️ Phase 13 — Historical Linguistic Evidence Lab | ঐতিহাসিক ভাষাগত প্রমাণাগার", expanded=False):
        st.write(
            "আগের Historical Text Explorer ও live corpus frequency অনুসন্ধানের পরিপূরক হিসেবে "
            "এখানে অভিধানের বক্তব্য, পাণ্ডুলিপির catalogue record, তারিখের ভিত্তি এবং পরস্পরবিরোধী "
            "ঐতিহাসিক দাবিগুলি আলাদা করে পরীক্ষা করুন। বাংলা ও ইংরেজি—দুই ভাষাই সমর্থিত।"
        )
        st.caption(
            "Catalogue record মানেই পাণ্ডুলিপি সরাসরি দেখা নয়; অভিধানের earliest date মানেই "
            "শব্দটির নিশ্চিত প্রথম ব্যবহার নয়। প্রতিটি প্রমাণের ধরন ও সীমাবদ্ধতা আলাদা করে দেখানো হবে।"
        )
        tabs = st.tabs([
            "📜 Attestation Evidence Ledger",
            "📚 Dictionary Comparison",
            "🗃️ Manuscript & Archive Finder",
            "⚖️ Conflicting Claims Audit",
        ])
        configs = [
            ("attestation", "Historical Attestation Evidence Ledger", ATTESTATION,
             "Investigate the target word or expression in dated texts. Search historically relevant dictionaries, editions and digital archives. Return distinct candidate records only where a traceable source exists. For each record distinguish composition date, surviving manuscript-copy date, first-print date and edition date; state the dating basis. Quote only a short passage actually visible in a source or explicitly label it as reproduced by a historical dictionary. Do not call a search-result-only lead a verified occurrence. Keep unverified leads out of records and explain them in research_gaps. Never imply exhaustive coverage."),
            ("dictionary", "Historical Dictionary Comparison Desk", DICTIONARIES,
             "Compare authoritative historical and etymological dictionary entries for the target. For Bengali consider relevant historical dictionaries and scholarly lexicons; for English consider OED where accessible, MED, DOE resources, Etymonline only as a secondary lead, and specialist dictionaries. Do not imply subscription access or fabricate entry text. Distinguish a dictionary's earliest quotation from independently inspected primary evidence. Compare headword, senses, etymology, date claims and evidence basis. If an entry cannot be accessed, report that limitation instead of inventing its contents."),
            ("catalogue", "Manuscript & Archive Catalogue Finder", CATALOGUE,
             "Find catalogue records for manuscripts, inscriptions, early printed books or archival witnesses relevant to the target word, text or research question. Prefer institutional catalogues and repositories. Record exact shelfmark/identifier only if shown in the source. Separate catalogue metadata, palaeographic dating, manuscript-copy date, composition date and modern digitisation date. A catalogue description is not proof that the word occurs in the manuscript. Never invent shelfmarks, folio numbers or contents. If no exact record is found, return an empty records array and describe search coverage."),
            ("conflicts", "Historical Claim Conflict Audit", CONFLICTS,
             "Audit competing claims about the origin, earliest attestation, meaning or date of the target. Present each position with its source type, evidence, counter-evidence and source link. Identify false disagreements caused by comparing composition date with manuscript-copy or publication date. Distinguish scholarly consensus, minority proposals, dictionary statements and unsourced popular claims. Do not force a single answer when evidence is insufficient; state exactly what can and cannot be concluded.")
        ]
        for tab, config in zip(tabs, configs):
            ident, title, schema, guidance = config
            with tab:
                with st.form("phase13_" + ident + "_form"):
                    language = st.radio(
                        "Explanation language / ব্যাখ্যার ভাষা",
                        ["Bengali", "English"], horizontal=True,
                        key="phase13_" + ident + "_language"
                    )
                    target = st.text_input(
                        "Word, text, manuscript or historical claim / শব্দ, পাঠ্য বা দাবি",
                        max_chars=220,
                        placeholder="যেমন: আলো / light / Charyapada / earliest use of a word",
                        key="phase13_" + ident + "_target"
                    )
                    context = st.text_input(
                        "Optional context / অতিরিক্ত প্রসঙ্গ (ঐচ্ছিক)",
                        max_chars=220,
                        placeholder="যেমন: medieval Bengali, Old English, a proposed date",
                        key="phase13_" + ident + "_context"
                    )
                    submit = st.form_submit_button(
                        "Start evidence research / প্রমাণ অনুসন্ধান শুরু করুন",
                        type="primary", use_container_width=True
                    )
                if submit:
                    if not target.strip():
                        st.warning("Please enter a research target.")
                    else:
                        question = target.strip() + ("\nAdditional context: " + context.strip() if context.strip() else "")
                        try:
                            with st.spinner("Searching dictionaries, catalogues and scholarly evidence…"):
                                data, sources = _research(
                                    st, requests, api_url, model, language,
                                    guidance + "\nResearch target: " + question, schema
                                )
                            st.session_state["phase13_" + ident + "_result"] = {
                                "question": question, "language": language, "data": data, "sources": sources
                            }
                            st.session_state.pop("phase13_" + ident + "_error", None)
                        except Exception as exc:
                            st.session_state.pop("phase13_" + ident + "_result", None)
                            st.session_state["phase13_" + ident + "_error"] = str(exc)
                error = st.session_state.get("phase13_" + ident + "_error")
                if error:
                    st.error(error)
                saved = st.session_state.get("phase13_" + ident + "_result")
                if not saved:
                    continue
                data, sources = saved["data"], saved["sources"]
                st.markdown("### " + title)
                st.markdown("**Research target:** " + saved["question"])
                if ident == "attestation":
                    st.write(data.get("overview", ""))
                    _render_records(st, data.get("records", []), [
                        ("form", "Historical form"), ("language_or_dialect", "Language / dialect"),
                        ("attributed_author", "Author"), ("date_claimed", "Date claimed"),
                        ("date_type", "What this date represents"), ("dating_basis", "Dating basis"),
                        ("passage_or_description", "Passage / description"),
                        ("contextual_meaning", "Contextual meaning"), ("evidence_class", "Evidence class"),
                        ("locator", "Page / line / folio locator"), ("confidence", "Confidence"),
                        ("limitations", "Limitations")
                    ], "No sufficiently traceable dated record was found.")
                    for key, heading in [("date_cautions", "Date interpretation"), ("coverage", "Search coverage"), ("research_gaps", "Research gaps")]:
                        if data.get(key):
                            st.markdown("**" + heading + "**")
                            st.write(data[key])
                elif ident == "dictionary":
                    st.write(data.get("overview", ""))
                    _render_records(st, data.get("entries", []), [
                        ("edition_or_date", "Edition / date"), ("headword", "Headword"),
                        ("definition", "Definition"), ("etymology_statement", "Etymology statement"),
                        ("earliest_date_claimed", "Earliest date claimed"),
                        ("quotation_or_example", "Quotation / example"),
                        ("evidence_basis", "Evidence basis"), ("confidence", "Confidence"),
                        ("agreement_or_difference", "Comparison note")
                    ], "No accessible dictionary entry could be established for this query.")
                    for key, heading in [("comparison", "Comparison"), ("unresolved_questions", "Unresolved questions"), ("research_gaps", "Research gaps")]:
                        if data.get(key):
                            st.markdown("**" + heading + "**")
                            st.write(data[key])
                elif ident == "catalogue":
                    st.write(data.get("overview", ""))
                    _render_records(st, data.get("records", []), [
                        ("institution", "Institution"), ("shelfmark_or_id", "Shelfmark / identifier"),
                        ("language_or_script", "Language / script"), ("material_or_format", "Material / format"),
                        ("catalogue_date", "Catalogue record date"), ("copy_or_creation_date", "Manuscript / object date"),
                        ("description", "Catalogue description"), ("access_or_digitisation", "Access / digitisation"),
                        ("evidence_status", "What this record establishes"), ("confidence", "Confidence"),
                        ("limitations", "Limitations")
                    ], "No exact catalogue record could be established from the sources searched.")
                    for key, heading in [("search_strategy", "Search strategy"), ("cautions", "Catalogue cautions"), ("research_gaps", "Research gaps")]:
                        if data.get(key):
                            st.markdown("**" + heading + "**")
                            st.write(data[key])
                else:
                    st.markdown("**Overall assessment**")
                    st.write(data.get("overall_assessment", ""))
                    _render_records(st, data.get("claims", []), [
                        ("source_or_scholar", "Source / scholar"), ("source_type", "Source type"),
                        ("date_or_position", "Date / position"), ("supporting_evidence", "Supporting evidence"),
                        ("counter_evidence", "Counter-evidence"), ("confidence", "Confidence")
                    ], "No distinct sourced positions were returned.")
                    for key, heading in [
                        ("why_sources_differ", "Why sources differ"),
                        ("what_can_be_concluded", "What can be concluded"),
                        ("what_cannot_yet_be_concluded", "What remains unproven"),
                        ("next_verification_steps", "Next verification steps")
                    ]:
                        if data.get(key):
                            st.markdown("**" + heading + "**")
                            st.write(data[key])
                if sources:
                    with st.expander("Google Search citations / গবেষণার সূত্র"):
                        for source in sources:
                            st.markdown("- [" + source.get("title", source["url"]) + "](" + source["url"] + ")")
                else:
                    st.warning("No Google Search citations returned. Treat claims as unverified.")
                if st.button("Save to Research Library / Library-তে সংরক্ষণ করুন", key="phase13_" + ident + "_save"):
                    sections = [["Research result", json.dumps(data, ensure_ascii=False, indent=2)]]
                    add_to_library({
                        "kind": "phase13_" + ident,
                        "word": title + ": " + saved["question"],
                        "title": title + ": " + saved["question"],
                        "language": saved["language"],
                        "mode": "Phase 13 Historical Linguistic Evidence Lab",
                        "sections": sections,
                        "sources": sources,
                    })
                    st.success("Saved to Research Library.")
        st.caption(
            "Research integrity: a catalogue entry is not manuscript inspection; a dictionary date is not automatically "
            "the first-ever use; Google Search citations are research leads, not independent proof."
        )
