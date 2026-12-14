import json
from urllib.parse import urlparse

def _run(st, requests, api_url, model, word, language, kind, prompt, schema):
    key = st.secrets.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing from Streamlit Secrets.")
    full = ("Research the exact " + language + " word " + repr(word) + ". " + prompt +
            " Use Google Search grounding. Return only JSON matching the schema. " +
            "Never invent dates, quotations, dialect forms, IPA, coordinates or URLs. " +
            "Separate attested evidence from reconstruction and hypothesis. " +
            "If evidence is insufficient, return fewer items and state the gap. " +
            "Write explanations in " + language + ".")
    response = requests.post(api_url, headers={"Content-Type":"application/json","x-goog-api-key":key},
        json={"model":model,"input":full,"tools":[{"type":"google_search"}],
              "generation_config":{"thinking_level":"medium"},
              "response_format":{"type":"text","mime_type":"application/json","schema":schema}},
        timeout=(20,240))
    try:
        payload=response.json()
    except ValueError as exc:
        raise RuntimeError(kind + " response was unreadable.") from exc
    if not response.ok:
        raise RuntimeError(payload.get("error",{}).get("message","Research request failed."))
    output=""
    sources=[]
    for step in payload.get("steps",[]):
        if step.get("type")=="model_output":
            for block in step.get("content",[]):
                if block.get("type")=="text":
                    output += block.get("text","")
                    for a in block.get("annotations",[]):
                        if a.get("type")=="url_citation" and isinstance(a.get("url"),str):
                            u=a["url"]
                            sources.append({"url":u,"title":a.get("title") or urlparse(u).netloc})
    if not output:
        output=payload.get("output_text","")
    output=output.strip()
    if output.startswith("```"):
        output=output.split("\n",1)[-1].rsplit("```",1)[0].strip()
    try:
        data=json.loads(output)
    except (TypeError,json.JSONDecodeError) as exc:
        raise RuntimeError(kind + " did not return valid JSON.") from exc
    return data,list({x["url"].rstrip("/"):x for x in sources}.values())

def _s():
    return {"type":"string"}

TIMELINE={"type":"object","properties":{
 "stages":{"type":"array","items":{"type":"object","properties":{
  "sequence":{"type":"integer"},"period":_s(),"form":_s(),"meaning":_s(),"change":_s(),"evidence":_s(),"source":_s(),"url":_s(),"dating_note":_s()},
  "required":["sequence","period","form","meaning","change","evidence","source","url","dating_note"]}},
 "summary":_s(),"uncertainties":_s(),"method":_s()},
 "required":["stages","summary","uncertainties","method"]}
DIALECT={"type":"object","properties":{
 "variants":{"type":"array","items":{"type":"object","properties":{
  "region":_s(),"variety":_s(),"form":_s(),"pronunciation":_s(),"meaning":_s(),"usage":_s(),"evidence":_s(),"source":_s(),"url":_s(),"confidence":_s()},
  "required":["region","variety","form","pronunciation","meaning","usage","evidence","source","url","confidence"]}},
 "standard_form":_s(),"gaps":_s(),"method":_s()},
 "required":["variants","standard_form","gaps","method"]}
MIGRATION={"type":"object","properties":{
 "steps":{"type":"array","items":{"type":"object","properties":{
  "order":{"type":"integer"},"language_region":_s(),"form":_s(),"period":_s(),"process":_s(),"evidence":_s(),"source":_s(),"url":_s()},
  "required":["order","language_region","form","period","process","evidence","source","url"]}},
 "summary":_s(),"alternatives":_s(),"gaps":_s()},
 "required":["steps","summary","alternatives","gaps"]}
PRONUNCIATION={"type":"object","properties":{
 "ipa":_s(),"standard":_s(),"bengali_guide":_s(),"syllables":_s(),"stress_tone":_s(),
 "sounds":{"type":"array","items":{"type":"object","properties":{"sound":_s(),"description":_s(),"articulation":_s()},"required":["sound","description","articulation"]}},
 "variants":{"type":"array","items":{"type":"object","properties":{"variety":_s(),"ipa":_s(),"difference":_s(),"url":_s()},"required":["variety","ipa","difference","url"]}},
 "recording_note":_s(),"uncertainties":_s()},
 "required":["ipa","standard","bengali_guide","syllables","stress_tone","sounds","variants","recording_note","uncertainties"]}

def _save(st, add, word, language, title, data, sources, kind):
    add({"kind":kind,"word":word,"title":title,"language":language,"mode":"Phase 10 Language Explorer",
         "sections":[["Research result",json.dumps(data,ensure_ascii=False,indent=2)]],"sources":sources})

def render_language_explorer(st, requests, api_url, model, add_to_library):
    with st.expander("🧭 Phase 10 — Language Explorer | ভাষার ইতিহাস, উপভাষা, যাত্রা ও উচ্চারণ",expanded=False):
        st.write("চারটি নতুন গবেষণা-পথ: ঐতিহাসিক শব্দ-সময়রেখা, আঞ্চলিক ভাষার রূপ, শব্দের ভাষান্তর-যাত্রা এবং উচ্চারণ।")
        st.caption("Search citations are research leads, not independent proof. Dates, IPA and regional forms must be checked against the cited sources.")
        tabs=st.tabs(["🕰️ Historical Timeline","🗺️ Dialect Explorer","🌍 Word Migration","🔊 Pronunciation Lab"])
        configs=[
          ("timeline","Historical Word Timeline","Historical Word Timeline",TIMELINE,
           "Create a chronological timeline of attested forms and meanings; assign sequence numbers starting at 1 in chronological order. Distinguish composition, manuscript, publication and dictionary dates. Mark reconstructed forms clearly. Do not treat earliest surviving attestation as the word's birth date.",
           "stages"),
          ("dialect","Dialect & Regional Explorer","Dialect & Regional Usage",DIALECT,
           "Find documented regional and social variants. For Bengali consider Rarhi, Bangal, Varendri, Manbhumi, Sylheti and Chittagonian only where sources support them. Give exact forms and pronunciation only when documented. Never invent dialect words.",
           "variants"),
          ("migration","Word Migration Map","Word Migration Journey",MIGRATION,
           "Trace documented movement across languages or regions. Distinguish inheritance, direct and indirect borrowing, calquing and semantic parallel. Explain alternative pathways. Never infer a route from resemblance alone. Do not invent coordinates; provide only evidence-backed stages and source URLs.",
           "steps"),
          ("pronunciation","Pronunciation Laboratory","Pronunciation Laboratory",PRONUNCIATION,
           "Give a source-grounded IPA profile and identify the standard variety. Explain syllables, stress or tone and phoneme articulation. For Bengali add a practical Bengali-script guide. Include regional or historical variants only when documented; do not guess IPA.",
           "sounds")
        ]
        for tab,cfg in zip(tabs,configs):
            with tab:
                ident,title,kind,schema,prompt,listkey=cfg
                with st.form("phase10_"+ident+"_form"):
                    language=st.radio("Language / ভাষা",["Bengali","English"],horizontal=True,key="phase10_"+ident+"_lang")
                    word=st.text_input("Word / শব্দ",max_chars=80,placeholder="যেমন: আলো / light",key="phase10_"+ident+"_word")
                    go=st.form_submit_button("Research this word / অনুসন্ধান করুন",type="primary",use_container_width=True)
                if go:
                    if not word.strip():
                        st.warning("Please enter a word.")
                    else:
                        try:
                            with st.spinner("Searching historical and linguistic sources…"):
                                data,sources=_run(st,requests,api_url,model,word.strip(),language,kind,prompt,schema)
                            st.session_state["phase10_"+ident+"_result"]=(word.strip(),language,data,sources)
                            st.session_state.pop("phase10_"+ident+"_error",None)
                        except Exception as exc:
                            st.session_state.pop("phase10_"+ident+"_result",None)
                            st.session_state["phase10_"+ident+"_error"]=str(exc)
                err=st.session_state.get("phase10_"+ident+"_error")
                if err:
                    st.error(err)
                result=st.session_state.get("phase10_"+ident+"_result")
                if not result:
                    continue
                result_word,result_language,data,sources=result
                st.markdown("### "+result_word+" — "+title)
                if ident=="timeline":
                    items=sorted(data.get("stages",[]),key=lambda x:x.get("sequence",0))
                    for item in items:
                        with st.container(border=True):
                            st.markdown("**"+item.get("period","Date uncertain")+" · "+item.get("form","")+"**")
                            st.write(item.get("meaning",""))
                            st.caption(item.get("change","")+" · Evidence: "+item.get("evidence",""))
                            st.write(item.get("dating_note",""))
                            if item.get("url","").startswith("http"): st.markdown("[Open source]("+item["url"]+")")
                    if items:
                        dot=["digraph Timeline {","graph [rankdir=LR, bgcolor=\"transparent\", pad=\"0.25\"];","node [shape=box, style=\"rounded,filled\", fillcolor=\"#f4eadb\", color=\"#9a7957\", fontname=\"Arial\"];","edge [color=\"#8c3949\"];"]
                        for i,item in enumerate(items):
                            label=(str(item.get("period",""))+"\\n"+str(item.get("form",""))+"\\n"+str(item.get("meaning",""))).replace('"', "'")
                            dot.append(f'n{i} [label="{label}"]; ')
                            if i: dot.append(f"n{i-1} -> n{i};")
                        dot.append("}")
                        st.graphviz_chart("\n".join(dot),use_container_width=True)
                    st.write(data.get("summary",""))
                    st.warning(data.get("uncertainties",""))
                    st.caption(data.get("method",""))
                elif ident=="dialect":
                    st.info("Reference form: "+data.get("standard_form","Not established"))
                    for item in data.get("variants",[]):
                        with st.container(border=True):
                            st.markdown("**"+item.get("region","")+" · "+item.get("variety","")+"**")
                            st.write("Form: "+item.get("form","")+" · Pronunciation: "+item.get("pronunciation",""))
                            st.write("Meaning: "+item.get("meaning",""))
                            st.write(item.get("usage",""))
                            st.caption(item.get("confidence","")+" · "+item.get("evidence",""))
                            if item.get("url","").startswith("http"): st.markdown("[Open evidence]("+item["url"]+")")
                    st.write("Coverage gaps: "+data.get("gaps",""))
                    st.caption(data.get("method",""))
                elif ident=="migration":
                    steps=sorted(data.get("steps",[]),key=lambda x:x.get("order",0))
                    for item in steps:
                        with st.container(border=True):
                            st.markdown("**"+str(item.get("order",""))+". "+item.get("language_region","")+" · "+item.get("period","")+"**")
                            st.markdown("Form: "+item.get("form",""))
                            st.write(item.get("process",""))
                            st.caption("Evidence: "+item.get("evidence",""))
                            if item.get("url","").startswith("http"): st.markdown("[Open evidence]("+item["url"]+")")
                    if steps:
                        dot=["digraph Migration {","graph [rankdir=LR, bgcolor=\"transparent\", pad=\"0.25\"];","node [shape=box, style=\"rounded,filled\", fillcolor=\"#e4edf5\", color=\"#55738f\", fontname=\"Arial\"];","edge [color=\"#55738f\"];"]
                        for i,item in enumerate(steps):
                            label=(str(item.get("language_region",""))+"\\n"+str(item.get("period",""))+"\\n"+str(item.get("form",""))).replace('"', "'")
                            dot.append(f'n{i} [label="{label}"]; ')
                            if i: dot.append(f"n{i-1} -> n{i};")
                        dot.append("}")
                        st.markdown("**Linguistic journey diagram**")
                        st.graphviz_chart("\n".join(dot),use_container_width=True)
                    st.write(data.get("summary",""))
                    st.markdown("**Alternative explanations**")
                    st.write(data.get("alternatives",""))
                    st.write("Research gaps: "+data.get("gaps",""))
                else:
                    st.metric("IPA",data.get("ipa","Not established"))
                    st.caption("Standard variety: "+data.get("standard",""))
                    st.write("Bengali-script guide: "+data.get("bengali_guide",""))
                    st.write("Syllables: "+data.get("syllables","")+" · Stress/tone: "+data.get("stress_tone",""))
                    for sound in data.get("sounds",[]):
                        st.markdown("**"+sound.get("sound","")+" · "+sound.get("description","")+"**")
                        st.write(sound.get("articulation",""))
                    for variant in data.get("variants",[]):
                        st.write(variant.get("variety","")+" · "+variant.get("ipa","")+" — "+variant.get("difference",""))
                        if variant.get("url","").startswith("http"): st.markdown("[Open evidence]("+variant["url"]+")")
                    st.write("Recording guidance: "+data.get("recording_note",""))
                    st.warning(data.get("uncertainties",""))
                if sources:
                    with st.expander("Google Search citations / অনুসন্ধানের সূত্র"):
                        for source in sources: st.markdown("- ["+source.get("title",source["url"])+"]("+source["url"]+")")
                else:
                    st.warning("No Google Search citations returned. Treat claims as unverified.")
                if st.button("Save to Research Library / Library-তে সংরক্ষণ করুন",key="phase10_"+ident+"_save"):
                    _save(st,add_to_library,result_word,result_language,title+": "+result_word,data,sources,kind)
                    st.success("Saved to Research Library.")
