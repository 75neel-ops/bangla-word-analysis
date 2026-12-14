import json
from urllib.parse import urlparse

def _s():
    return {"type": "string"}

def _research(st, requests, api_url, model, language, prompt, schema):
    key = st.secrets.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing from Streamlit Secrets.")
    instruction = ("Act as a historical linguist. Use Google Search grounding. Return only JSON matching the schema. "
        "Never infer ancestry from resemblance alone. Distinguish inheritance, borrowing, calquing, chance resemblance and semantic parallel. "
        "Do not invent forms, dates, quotations or URLs. Separate evidence, hypothesis and uncertainty. "
        "Prefer specialist dictionaries, grammars, peer-reviewed research and primary texts. If evidence is weak, say so. "
        "Write explanations in " + language + ".\n\n" + prompt)
    response = requests.post(api_url, headers={"Content-Type":"application/json","x-goog-api-key":key},
        json={"model":model,"input":instruction,"tools":[{"type":"google_search"}],
        "generation_config":{"thinking_level":"medium"},
        "response_format":{"type":"text","mime_type":"application/json","schema":schema}}, timeout=(20,240))
    try:
        payload=response.json()
    except ValueError as exc:
        raise RuntimeError("The research service returned an unreadable response.") from exc
    if not response.ok:
        raise RuntimeError(payload.get("error",{}).get("message","Research request failed."))
    output, sources = "", []
    for step in payload.get("steps",[]):
        if step.get("type")=="model_output":
            for block in step.get("content",[]):
                if block.get("type")=="text":
                    output += block.get("text","")
                    for ann in block.get("annotations",[]):
                        if ann.get("type")=="url_citation" and isinstance(ann.get("url"),str):
                            url=ann["url"]
                            sources.append({"url":url,"title":ann.get("title") or urlparse(url).netloc})
    if not output: output=payload.get("output_text","")
    output=output.strip()
    if output.startswith("```"): output=output.split("\n",1)[-1].rsplit("```",1)[0].strip()
    try: data=json.loads(output)
    except (TypeError,json.JSONDecodeError) as exc: raise RuntimeError("Invalid structured research response.") from exc
    return data,list({x["url"].rstrip("/"):x for x in sources}.values())

CONNECTION={"type":"object","properties":{
 "verdict":_s(),"relationship_type":_s(),"summary":_s(),
 "languages":{"type":"array","items":{"type":"object","properties":{
 "language":_s(),"family":_s(),"form":_s(),"meaning":_s(),"status":_s(),"evidence":_s(),"source":_s(),"url":_s()},
 "required":["language","family","form","meaning","status","evidence","source","url"]}},
 "alternatives":{"type":"array","items":{"type":"string"}},"uncertainties":_s(),"method":_s()},
 "required":["verdict","relationship_type","summary","languages","alternatives","uncertainties","method"]}
SEMANTIC={"type":"object","properties":{
 "core_concept":_s(),"summary":_s(),
 "senses":{"type":"array","items":{"type":"object","properties":{
 "sense":_s(),"period":_s(),"context":_s(),"mechanism":_s(),"evidence":_s(),"source":_s(),"url":_s(),"confidence":_s()},
 "required":["sense","period","context","mechanism","evidence","source","url","confidence"]}},
 "uncertainties":_s(),"method":_s()},
 "required":["core_concept","summary","senses","uncertainties","method"]}
NETWORK={"type":"object","properties":{
 "summary":_s(),
 "nodes":{"type":"array","items":{"type":"object","properties":{
 "id":_s(),"word":_s(),"language":_s(),"meaning":_s(),"relation_type":_s(),"evidence":_s(),"url":_s()},
 "required":["id","word","language","meaning","relation_type","evidence","url"]}},
 "edges":{"type":"array","items":{"type":"object","properties":{
 "from":_s(),"to":_s(),"relationship":_s(),"confidence":_s(),"explanation":_s()},
 "required":["from","to","relationship","confidence","explanation"]}},
 "uncertainties":_s(),"method":_s()},
 "required":["summary","nodes","edges","uncertainties","method"]}
FALSE={"type":"object","properties":{
 "summary":_s(),
 "comparisons":{"type":"array","items":{"type":"object","properties":{
 "word_a":_s(),"language_a":_s(),"meaning_a":_s(),"origin_a":_s(),
 "word_b":_s(),"language_b":_s(),"meaning_b":_s(),"origin_b":_s(),
 "relationship":_s(),"why_misleading":_s(),"evidence":_s(),"source":_s(),"url":_s(),"confidence":_s()},
 "required":["word_a","language_a","meaning_a","origin_a","word_b","language_b","meaning_b","origin_b","relationship","why_misleading","evidence","source","url","confidence"]}},
 "uncertainties":_s(),"method":_s()},
 "required":["summary","comparisons","uncertainties","method"]}

def render_linguistic_intelligence_lab(st, requests, api_url, model, add_to_library):
    with st.expander("🧠 Phase 11 — Linguistic Intelligence Lab | ভাষাগত বুদ্ধিমত্তা গবেষণাগার", expanded=False):
        st.write("প্রাচীন ভাষার সম্পর্ক, শব্দার্থের বিবর্তন, শব্দের নেটওয়ার্ক এবং বিভ্রান্তিকর শব্দ-সাদৃশ্য অনুসন্ধান করুন। বাংলা ও ইংরেজি—দুই ভাষাতেই।")
        st.caption("শব্দের বানান বা উচ্চারণে মিল থাকলেই ঐতিহাসিক সম্পর্ক প্রমাণিত হয় না। প্রমাণ, বিকল্প ব্যাখ্যা ও অনিশ্চয়তা আলাদা করে দেখুন।")
        tabs=st.tabs(["🏺 Ancient Connections","🧬 Semantic DNA","🕸️ Word Network","🎭 False Friends"])
        configs=[
          ("connection","Ancient Language Connection Explorer",CONNECTION,
           "Assess possible historical connections for the target word. Compare attested forms, regular sound correspondences, morphology, chronology and contact. Distinguish cognacy, borrowing, uncertain proposal and superficial resemblance. Include counter-evidence. If only one word is given, select careful cross-language comparisons."),
          ("semantic","Semantic DNA Explorer",SEMANTIC,
           "Trace documented senses through time. Explain metaphor, metonymy, specialization, generalization and evaluative change where supported. Distinguish dated attestations from undated senses; do not invent a linear history."),
          ("network","Word Relationship Network",NETWORK,
           "Create a compact evidence-led network around the target. Include cognates, loans, calques and semantic relatives only when supported. Label relation types precisely. Use unique node IDs and edges only between existing IDs. Never connect words by resemblance alone."),
          ("false","False Friends Explorer",FALSE,
           "Find documented false friends or misleading lookalikes involving the target and Bengali or English. Explain actual meanings and origins. Do not call true cognates false friends. If no reliable examples exist, return an empty list and explain.")
        ]
        for tab,cfg in zip(tabs,configs):
            ident,title,schema,prompt=cfg
            with tab:
                with st.form("phase11_"+ident+"_form"):
                    language=st.radio("Explanation language / ব্যাখ্যার ভাষা",["Bengali","English"],horizontal=True,key="phase11_"+ident+"_lang")
                    word=st.text_input("Word or research question / শব্দ বা প্রশ্ন",max_chars=180,placeholder="যেমন: আলো / light / mother",key="phase11_"+ident+"_word")
                    extra=st.text_input("Optional comparison / অতিরিক্ত ভাষা বা শব্দ (ঐচ্ছিক)",max_chars=180,placeholder="যেমন: Sanskrit, Greek, Latin",key="phase11_"+ident+"_extra")
                    go=st.form_submit_button("Start research / গবেষণা শুরু করুন",type="primary",use_container_width=True)
                if go:
                    if not word.strip(): st.warning("Please enter a word or question.")
                    else:
                        question=word.strip()+("\nAdditional comparison: "+extra.strip() if extra.strip() else "")
                        try:
                            with st.spinner("Searching linguistic references and evaluating evidence…"):
                                data,sources=_research(st,requests,api_url,model,language,prompt+"\nResearch target: "+question,schema)
                            st.session_state["phase11_"+ident+"_result"]=(question,language,data,sources)
                            st.session_state.pop("phase11_"+ident+"_error",None)
                        except Exception as exc:
                            st.session_state.pop("phase11_"+ident+"_result",None)
                            st.session_state["phase11_"+ident+"_error"]=str(exc)
                if st.session_state.get("phase11_"+ident+"_error"): st.error(st.session_state["phase11_"+ident+"_error"])
                result=st.session_state.get("phase11_"+ident+"_result")
                if not result: continue
                question,result_language,data,sources=result
                st.markdown("### "+title)
                st.markdown("**Research target:** "+question)
                if ident=="connection":
                    st.metric("Assessment / মূল্যায়ন",data.get("verdict","Not established"))
                    st.caption("Relationship type: "+data.get("relationship_type","Not established"))
                    st.write(data.get("summary",""))
                    for item in data.get("languages",[]):
                        with st.container(border=True):
                            st.markdown("**"+item.get("language","")+" · "+item.get("family","")+"**")
                            st.write("Form: "+item.get("form","")+" · Meaning: "+item.get("meaning",""))
                            st.caption(item.get("status","")+" · "+item.get("evidence",""))
                            if item.get("url","").startswith("http"): st.markdown("[Open source]("+item["url"]+")")
                    for alt in data.get("alternatives",[]): st.write("Alternative: "+alt)
                elif ident=="semantic":
                    st.metric("Core concept",data.get("core_concept","Not established"))
                    st.write(data.get("summary",""))
                    for item in data.get("senses",[]):
                        with st.container(border=True):
                            st.markdown("**"+item.get("period","Date uncertain")+" · "+item.get("sense","")+"**")
                            st.caption(item.get("context","")+" · Mechanism: "+item.get("mechanism",""))
                            st.write(item.get("evidence",""))
                            st.caption("Confidence: "+item.get("confidence","Not assessed"))
                            if item.get("url","").startswith("http"): st.markdown("[Open source]("+item["url"]+")")
                elif ident=="network":
                    st.write(data.get("summary",""))
                    nodes=data.get("nodes",[]); edges=data.get("edges",[]); valid={n.get("id") for n in nodes}
                    if nodes:
                        dot=["graph WordNetwork {",'graph [bgcolor="transparent", overlap=false];','node [shape=box,style="rounded,filled",fillcolor="#eef3f8",color="#526b83"];','edge [color="#8b6a48",fontsize=9];']
                        for n in nodes:
                            label=(n.get("word","")+"\\n"+n.get("language","")+"\\n"+n.get("meaning","")).replace('"',"'")
                            dot.append('"'+n.get("id","")+'" [label="'+label+'"];')
                        for e in edges:
                            if e.get("from") in valid and e.get("to") in valid:
                                dot.append('"'+e["from"]+'" -- "'+e["to"]+'" [label="'+e.get("relationship","")+" · "+e.get("confidence","")+'"];')
                        dot.append("}")
                        st.graphviz_chart("\n".join(dot),use_container_width=True)
                    for n in nodes:
                        st.write("**"+n.get("word","")+" ("+n.get("language","")+")** — "+n.get("relation_type","")+" · "+n.get("meaning",""))
                        st.caption(n.get("evidence",""))
                        if n.get("url","").startswith("http"): st.markdown("[Open source]("+n["url"]+")")
                    for e in edges: st.write(e.get("from","")+" → "+e.get("to","")+": "+e.get("relationship","")+" — "+e.get("explanation",""))
                else:
                    st.write(data.get("summary",""))
                    if not data.get("comparisons"): st.info("No sufficiently documented false-friend examples were established.")
                    for item in data.get("comparisons",[]):
                        with st.container(border=True):
                            st.markdown("**"+item.get("word_a","")+" ("+item.get("language_a","")+")** — "+item.get("meaning_a",""))
                            st.write("Origin: "+item.get("origin_a",""))
                            st.markdown("**versus "+item.get("word_b","")+" ("+item.get("language_b","")+")** — "+item.get("meaning_b",""))
                            st.write("Origin: "+item.get("origin_b",""))
                            st.caption("Relationship: "+item.get("relationship","")+" · Confidence: "+item.get("confidence",""))
                            st.write(item.get("why_misleading","")+"\n"+item.get("evidence",""))
                            if item.get("url","").startswith("http"): st.markdown("[Open source]("+item["url"]+")")
                if data.get("uncertainties"): st.warning("Uncertainties and evidence gaps: "+data["uncertainties"])
                if data.get("method"): st.caption("Method: "+data["method"])
                if sources:
                    with st.expander("Google Search citations / গবেষণার সূত্র"):
                        for source in sources: st.markdown("- ["+source.get("title",source["url"])+"]("+source["url"]+")")
                else: st.warning("No Google Search citations returned. Treat claims as unverified.")
                if st.button("Save to Research Library / Library-তে সংরক্ষণ করুন",key="phase11_"+ident+"_save"):
                    add_to_library({"kind":"phase11_"+ident,"word":title+": "+question,"title":title+": "+question,
                        "language":result_language,"mode":"Phase 11 Linguistic Intelligence Lab",
                        "sections":[["Research result",json.dumps(data,ensure_ascii=False,indent=2)]],"sources":sources})
                    st.success("Saved to Research Library.")
