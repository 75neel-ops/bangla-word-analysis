import json
from urllib.parse import urlparse


def _s():
    return {"type": "string"}


def _research(st, requests, api_url, model, language, prompt, schema):
    key = st.secrets.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing from Streamlit Secrets.")
    instruction = (
        "Act as a historical and comparative linguist. Use Google Search grounding. "
        "Return JSON matching the schema. Similarity alone is never evidence of common ancestry. "
        "Distinguish inheritance, borrowing, contact influence, calquing, semantic parallel and chance resemblance. "
        "For cognacy, require regular sound correspondences across multiple examples, morphology and chronology. "
        "Mark reconstructed forms with an asterisk and explicitly label them reconstructed, never attested. "
        "Do not invent forms, dates, citations, quotations, page numbers or URLs. "
        "Prefer specialist dictionaries, grammars, peer-reviewed studies and primary texts. "
        "Separate evidence, inference, disputed proposals and uncertainty. "
        "Use confidence labels: Established, Probable, Debated, Speculative, Unverified, or No evidence found. "
        "If evidence is weak, say so. Write explanations in " + language + ".\n\n" + prompt
    )
    response = requests.post(
        api_url, headers={"Content-Type": "application/json", "x-goog-api-key": key},
        json={"model": model, "input": instruction, "tools": [{"type": "google_search"}],
              "generation_config": {"thinking_level": "medium"},
              "response_format": {"type": "text", "mime_type": "application/json", "schema": schema}},
        timeout=(20, 300),
    )
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("The research service returned an unreadable response.") from exc
    if not response.ok:
        raise RuntimeError(payload.get("error", {}).get("message", "Research request failed."))
    output, sources = "", []
    for step in payload.get("steps", []):
        if step.get("type") == "model_output":
            for block in step.get("content", []):
                if block.get("type") == "text":
                    output += block.get("text", "")
                    for ann in block.get("annotations", []):
                        if ann.get("type") == "url_citation" and isinstance(ann.get("url"), str):
                            url = ann["url"]
                            sources.append({"url": url, "title": ann.get("title") or urlparse(url).netloc})
    if not output:
        output = payload.get("output_text", "")
    output = output.strip()
    if output.startswith("```"):
        output = output.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        data = json.loads(output)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The research service did not return valid structured JSON.") from exc
    return data, list({x["url"].rstrip("/"): x for x in sources}.values())


def _schema(properties, required):
    return {"type": "object", "properties": properties, "required": required}


def _array(item_properties, required):
    return {"type": "array", "items": _schema(item_properties, required)}


TREE = _schema({
    "overview": _s(),
    "family_status": _s(),
    "branches": _array({"family": _s(), "ancestor": _s(), "languages": _s(),
        "evidence": _s(), "confidence": _s(), "source": _s(), "url": _s()},
        ["family", "ancestor", "languages", "evidence", "confidence", "source", "url"]),
    "classification_notes": _s(), "uncertainties": _s(), "method": _s()
}, ["overview", "family_status", "branches", "classification_notes", "uncertainties", "method"])

COMPARE = _schema({
    "overview": _s(),
    "profiles": _array({"language": _s(), "form": _s(), "transliteration": _s(),
        "meaning": _s(), "morphology": _s(), "origin_status": _s(), "evidence": _s(),
        "confidence": _s(), "source": _s(), "url": _s()},
        ["language", "form", "transliteration", "meaning", "morphology", "origin_status", "evidence", "confidence", "source", "url"]),
    "relationships": _array({"language_pair": _s(), "relationship": _s(), "sound_correspondence": _s(),
        "chronology": _s(), "evidence": _s(), "confidence": _s(), "alternative": _s(), "url": _s()},
        ["language_pair", "relationship", "sound_correspondence", "chronology", "evidence", "confidence", "alternative", "url"]),
    "conclusion": _s(), "gaps": _s(), "method": _s()
}, ["overview", "profiles", "relationships", "conclusion", "gaps", "method"])

SOUND = _schema({
    "overview": _s(),
    "changes": _array({"period": _s(), "language_or_variety": _s(), "input_form": _s(),
        "output_form": _s(), "ipa_or_description": _s(), "process": _s(), "conditioning": _s(),
        "examples": _s(), "evidence": _s(), "confidence": _s(), "source": _s(), "url": _s()},
        ["period", "language_or_variety", "input_form", "output_form", "ipa_or_description", "process", "conditioning", "examples", "evidence", "confidence", "source", "url"]),
    "regularity_assessment": _s(), "counterexamples": _s(), "gaps": _s(), "method": _s()
}, ["overview", "changes", "regularity_assessment", "counterexamples", "gaps", "method"])

CONTACT = _schema({
    "overview": _s(),
    "episodes": _array({"period": _s(), "region": _s(), "languages": _s(), "historical_context": _s(),
        "vocabulary_or_forms": _s(), "mechanism": _s(), "direction": _s(), "evidence": _s(),
        "confidence": _s(), "source": _s(), "url": _s()},
        ["period", "region", "languages", "historical_context", "vocabulary_or_forms", "mechanism", "direction", "evidence", "confidence", "source", "url"]),
    "limits_and_alternatives": _s(), "gaps": _s(), "method": _s()
}, ["overview", "episodes", "limits_and_alternatives", "gaps", "method"])


def render_comparative_linguistics_atlas(st, requests, api_url, model, add_to_library):
    with st.expander("🌳 Phase 12 — Comparative Linguistics & Language Family Atlas | তুলনামূলক ভাষাতত্ত্ব ও ভাষা-পরিবার মানচিত্র", expanded=False):
        st.write(
            "ভাষার পরিবার, বাংলা শব্দের আন্তঃভাষিক তুলনা, নিয়মিত ধ্বনি-পরিবর্তন এবং ভাষা-সংস্পর্শের ইতিহাস—"
            "চারটি পৃথক গবেষণাগারে অনুসন্ধান করুন। বাংলা ও ইংরেজি উভয় বিষয়ই নেওয়া যাবে।"
        )
        st.warning(
            "গবেষণা-নীতি: শব্দের বানান, উচ্চারণ বা অর্থে মিল একা common ancestry প্রমাণ করে না। "
            "প্রতিটি সিদ্ধান্তে প্রমাণ, উৎস, confidence, বিকল্প ব্যাখ্যা ও সীমাবদ্ধতা আলাদা করে দেখানো হবে।"
        )
        tabs = st.tabs(["🌳 Language Family Tree", "🔎 Bengali Across Languages",
                        "🔊 Sound Change Lab", "🌏 Contact & Cultural Exchange"])
        configs = [
            ("tree", "Language Family Tree", TREE,
             "Map the established family classification and branching history for the named language or set of languages. Identify the accepted family and subgroup, the status of each classification, and the evidence behind it. Distinguish established family membership from disputed macro-family proposals. Use reconstructed proto-language names only with an asterisk and label them reconstructed. Do not create a literal tree where classification is uncertain. Research target: "),
            ("compare", "Bengali Across Languages", COMPARE,
             "Compare the target Bengali word with relevant forms in Sanskrit, Old/Middle Indo-Aryan (including Prakrit and Pali), Assamese, Odia, Hindi and other relevant languages; include Tamil or other non-Indo-Aryan languages only when there is a meaningful evidence-based comparison. Preserve original scripts. For every form distinguish attested from reconstructed, identify immediate donor versus ultimate origin, and classify pairwise relationships. Do not assume a Sanskrit source simply because it is a prestigious or related language. Research target: "),
            ("sound", "Sound Change Laboratory", SOUND,
             "Investigate documented sound changes relevant to the target language, word or comparison. Explain input and output forms, IPA where reliable, phonological environment, chronology and multiple supporting examples. Distinguish regular sound laws from isolated analogy, dialect variation, borrowing and spelling change. State whether a proposed correspondence is supported across multiple lexical items. Research target: "),
            ("contact", "Language Contact & Cultural Exchange", CONTACT,
             "Investigate documented contact episodes involving the named languages, region or word. Consider trade, migration, administration, religion, education, conquest and cultural exchange only where historical evidence supports them. Identify donor and recipient direction when known, distinguish direct from indirect borrowing, and explain adaptation in sound, morphology and meaning. Avoid attributing words to a historical event merely because the chronology seems plausible. Research target: ")
        ]
        for tab, config in zip(tabs, configs):
            ident, title, schema, prompt = config
            with tab:
                with st.form("phase12_" + ident + "_form"):
                    language = st.radio("Explanation language / ব্যাখ্যার ভাষা",
                        ["Bengali", "English"], horizontal=True, key="phase12_" + ident + "_language")
                    target = st.text_area("Language, word or research question / ভাষা, শব্দ বা গবেষণা-প্রশ্ন",
                        max_chars=500, height=85,
                        placeholder=("যেমন: বাংলা ও অসমীয়া ভাষার সম্পর্ক" if ident == "tree" else
                                     "যেমন: আলো — Sanskrit, Prakrit, Assamese, Odia, Hindi" if ident == "compare" else
                                     "যেমন: বাংলা শব্দে সংস্কৃতের ধ্বনি-পরিবর্তন" if ident == "sound" else
                                     "যেমন: বাংলায় ফারসি ও পর্তুগিজ শব্দের প্রবেশ"),
                        key="phase12_" + ident + "_target")
                    extra = st.text_input("Optional focus / অতিরিক্ত দিক (ঐচ্ছিক)", max_chars=180,
                        placeholder="সময়কাল, অঞ্চল, ভাষা বা নির্দিষ্ট শব্দ", key="phase12_" + ident + "_extra")
                    go = st.form_submit_button("Start research / গবেষণা শুরু করুন",
                        type="primary", use_container_width=True)
                if go:
                    if not target.strip():
                        st.warning("Please enter a language, word or research question.")
                    else:
                        question = target.strip() + ("\nAdditional focus: " + extra.strip() if extra.strip() else "")
                        try:
                            with st.spinner("Searching scholarly linguistic and historical sources…"):
                                data, sources = _research(st, requests, api_url, model, language,
                                    prompt + question, schema)
                            st.session_state["phase12_" + ident + "_result"] = (question, language, data, sources)
                            st.session_state.pop("phase12_" + ident + "_error", None)
                        except Exception as exc:
                            st.session_state.pop("phase12_" + ident + "_result", None)
                            st.session_state["phase12_" + ident + "_error"] = str(exc)
                error = st.session_state.get("phase12_" + ident + "_error")
                if error:
                    st.error(error)
                saved = st.session_state.get("phase12_" + ident + "_result")
                if not saved:
                    continue
                question, result_language, data, sources = saved
                st.markdown("### " + title)
                st.caption("Research target: " + question)
                st.write(data.get("overview", ""))
                if ident == "tree":
                    st.metric("Classification status", data.get("family_status", "Not established"))
                    for item in data.get("branches", []):
                        with st.container(border=True):
                            st.markdown("**" + item.get("family", "") + " · " + item.get("ancestor", "") + "**")
                            st.write(item.get("languages", ""))
                            st.write(item.get("evidence", ""))
                            st.caption("Confidence: " + item.get("confidence", "") + " · " + item.get("source", ""))
                            if item.get("url", "").startswith("http"):
                                st.markdown("[Open evidence](" + item["url"] + ")")
                    st.markdown("**Classification notes**")
                    st.write(data.get("classification_notes", ""))
                elif ident == "compare":
                    st.markdown("#### Word forms and profiles")
                    for item in data.get("profiles", []):
                        with st.container(border=True):
                            st.markdown("**" + item.get("language", "") + " · " + item.get("form", "") + "**")
                            st.write("Transliteration: " + item.get("transliteration", "") + " · Meaning: " + item.get("meaning", ""))
                            st.write("Morphology: " + item.get("morphology", ""))
                            st.caption(item.get("origin_status", "") + " · Confidence: " + item.get("confidence", ""))
                            st.write(item.get("evidence", ""))
                            if item.get("url", "").startswith("http"):
                                st.markdown("[Open source](" + item["url"] + ")")
                    st.markdown("#### Pairwise relationships")
                    for item in data.get("relationships", []):
                        with st.container(border=True):
                            st.markdown("**" + item.get("language_pair", "") + " — " + item.get("relationship", "") + "**")
                            st.caption("Confidence: " + item.get("confidence", ""))
                            st.write(item.get("sound_correspondence", ""))
                            st.write(item.get("chronology", ""))
                            st.write(item.get("evidence", ""))
                            if item.get("alternative"):
                                st.write("Alternative: " + item["alternative"])
                            if item.get("url", "").startswith("http"):
                                st.markdown("[Open evidence](" + item["url"] + ")")
                    st.markdown("**Conclusion**")
                    st.write(data.get("conclusion", ""))
                elif ident == "sound":
                    for item in data.get("changes", []):
                        with st.container(border=True):
                            st.markdown("**" + item.get("period", "Period uncertain") + " · " + item.get("language_or_variety", "") + "**")
                            st.write(item.get("input_form", "") + " → " + item.get("output_form", ""))
                            st.write(item.get("ipa_or_description", "") + " · Process: " + item.get("process", ""))
                            st.write("Environment: " + item.get("conditioning", ""))
                            st.write("Examples: " + item.get("examples", ""))
                            st.caption("Confidence: " + item.get("confidence", "") + " · " + item.get("source", ""))
                            st.write(item.get("evidence", ""))
                            if item.get("url", "").startswith("http"):
                                st.markdown("[Open source](" + item["url"] + ")")
                    st.markdown("**Regularity assessment**")
                    st.write(data.get("regularity_assessment", ""))
                    st.markdown("**Counterexamples and exceptions**")
                    st.write(data.get("counterexamples", ""))
                else:
                    for item in data.get("episodes", []):
                        with st.container(border=True):
                            st.markdown("**" + item.get("period", "Period uncertain") + " · " + item.get("region", "") + "**")
                            st.write("Languages: " + item.get("languages", ""))
                            st.write(item.get("historical_context", ""))
                            st.write("Forms / vocabulary: " + item.get("vocabulary_or_forms", ""))
                            st.caption("Mechanism: " + item.get("mechanism", "") + " · Direction: " + item.get("direction", ""))
                            st.write(item.get("evidence", ""))
                            st.caption("Confidence: " + item.get("confidence", "") + " · " + item.get("source", ""))
                            if item.get("url", "").startswith("http"):
                                st.markdown("[Open source](" + item["url"] + ")")
                    st.markdown("**Alternative explanations and limitations**")
                    st.write(data.get("limits_and_alternatives", ""))
                for key, heading in (("uncertainties", "Uncertainties"), ("gaps", "Research gaps"),
                                     ("method", "Methodology")):
                    value = data.get(key, "")
                    if value:
                        st.markdown("**" + heading + "**")
                        st.write(value)
                if sources:
                    with st.expander("Google Search citations / গবেষণার সূত্র"):
                        for source in sources:
                            st.markdown("- [" + source.get("title", source["url"]) + "](" + source["url"] + ")")
                else:
                    st.warning("No Google Search citations returned. Treat claims as unverified.")
                if st.button("Save to Research Library / Library-তে সংরক্ষণ করুন",
                             key="phase12_" + ident + "_save"):
                    sections = [["Research result", json.dumps(data, ensure_ascii=False, indent=2)]]
                    add_to_library({
                        "kind": "phase12_" + ident, "word": title + ": " + question,
                        "title": title + ": " + question, "language": result_language,
                        "mode": "Phase 12 Comparative Linguistics & Language Family Atlas",
                        "sections": sections, "sources": sources,
                    })
                    st.success("Saved to Research Library.")
        st.caption("Research integrity: Search citations are research leads, not independent proof. Verify important claims in the linked source itself.")
