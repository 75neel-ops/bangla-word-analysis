# Comparative Etymology — implementation design

## Goal
Add a source-grounded historical and comparative etymology module to the existing Bengali word analysis app. Preserve the existing grammatical and semantic analysis.

## Language-family coverage
- Indo-European (including a PIE stage only when supported)
- Austroasiatic (including Munda/Kol and Mon-Khmer branches)
- Dravidian
- Afro-Asiatic (Semitic, Egyptian, Berber, Cushitic, Chadic, Omotic)
- Turkic
- Sino-Tibetan (including Sinitic and Tibeto-Burman branches)
- Japonic
- Austronesian (including Malayic)
- Australian language families
- Niger-Congo and other African families
- Additional families when a credible source supports comparison
- Austric and other long-range proposals as hypotheses only, never established families by default

## Required distinctions
Every proposed cross-language relationship must be classified as one of:
1. Inherited cognate: supported descent from a reconstructed common ancestor.
2. Loanword: borrowing, with donor/recipient direction and approximate period when known.
3. Contact influence: structural or lexical influence without inherited cognacy.
4. Semantic parallel: similar meaning without demonstrated historical relationship.
5. Proposed/debated relationship: a named scholarly hypothesis with its evidence and counterarguments.
6. No established relationship: no reliable etymological link found.

Sound resemblance alone is never evidence of cognacy. Do not infer a Proto-language root for a word merely because a language family is on the coverage list.

## Per-word result schema
- Bengali headword, pronunciation, part of speech and senses.
- Established Bengali etymology and attested historical stages.
- Candidate language-family comparisons (including negative findings where useful).
- For each candidate: language, attested form, transliteration/IPA where available, gloss, reconstructed form, proto-language level, morphological analysis, sound correspondences, semantic development, relationship type, confidence, scholarly explanation, source citations and stable URLs.
- Separate evidence from AI-generated explanatory prose.
- Confidence: established / probable / disputed / speculative / no evidence found.
- Explicit caveat when a root cannot be reconstructed or its etymology is unknown.

## Output behaviour
Show only meaningful findings. Do not manufacture one result per family. Allow multiple competing etymologies where reputable sources disagree. Clearly distinguish a word's ultimate inherited origin from its immediate donor language. Preserve original scripts and provide transliteration.

## Data and source policy
Use authoritative etymological dictionaries, peer-reviewed publications, specialist databases and language-specific reference works. Record source title, author/editor, publication date, URL/DOI and the claim supported. Respect dataset licences and terms; do not bulk-scrape restricted resources.

Useful starting resources:
- University of Texas Indo-European Lexicon: https://lrc.la.utexas.edu/lex
- IE-CoR: https://iecor.clld.org/
- IE-CoR dataset paper (2025): https://doi.org/10.1038/s41597-025-05445-3
- Harvard guide to Indo-European dictionaries: https://guides.library.harvard.edu/c.php?g=310452&p=2072065

IE-CoR is Indo-European-specific; do not present it as a cross-family database. For other families, use family-specific specialist sources and document coverage gaps.

## Integration plan
1. Keep the existing word-analysis schema intact.
2. Add a dedicated comparative_etymology response field and UI panel.
3. Add schema validation and graceful fallback when the model returns incomplete data.
4. Collect citations from search grounding and display them adjacent to claims.
5. Later, move verified findings into a curated structured dataset/cache to reduce repeated AI calls and improve reproducibility.
6. Test a diverse set of Bengali inherited words, Sanskrit tatsama/tadbhava words, Persian/Arabic/Portuguese/English loans, and words of uncertain origin.
