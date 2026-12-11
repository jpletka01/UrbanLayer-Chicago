"""``search_code`` and ``get_code_section``: the Municipal Code of Chicago as we index it (PRD §5; Item 152).

Backed by ``retrieval/vector_search`` (local embeddings + Qdrant) and ``legislation.currency`` (what City Council
passed after the text's date). Two rules from the PRD:

- **The code must be available.** ``semantic_search`` and ``get_full_section`` answer ``[]`` / None when Qdrant
  fails, which a model would read as "nothing matched". ``semantic_search`` always raises then (Item 175) and ``get_full_section`` is called with ``raise_on_error=True`` here, so a
  failure is ``status: unavailable`` and an empty result is ``not_found``.
- **The text is dated.** Every result carries the code's current-through date, the Title 17 amendments since,
  and for each section the amendments that touch it (``amended_since``, the ``/section`` route's rule).

Sizes: a search returns at most 5 excerpts of at most ``EXCERPT_CHARS``; a section returns ``SECTION_CHARS`` at a
time with ``next_start`` for the rest (the Title 17 bulk tables run to 30,000 characters).
"""

from __future__ import annotations

import re

from backend.connector import facts as F
from backend.connector.envelope import Amendment, CodeText, Envelope, Fact, Warning
from backend.connector.find_parcel import BadInput

EXCERPT_CHARS = 2_200
SECTION_CHARS = 11_000
MAX_LIMIT = 5
MAX_AMENDMENTS = 8
_SECTION_RE = re.compile(r"^\d{1,2}[A-Za-z]?-[A-Za-z0-9.]{1,12}(-[A-Za-z0-9.]{1,12}){0,4}$")
_TITLE_RE = re.compile(r"^(?:title\s*)?(\d{1,2}[A-Za-z]?)$", re.IGNORECASE)

UNAVAILABLE = ("UrbanLayer's copy of the Municipal Code is unavailable right now, so nothing was searched. Say "
               "the code couldn't be checked; don't answer from memory as if it had been.")


def _amendments(section: str) -> list[Amendment]:
    from backend.legislation.currency import amendments_touching

    out = []
    for a in amendments_touching(section)[:MAX_AMENDMENTS]:
        out.append(Amendment(record=a.get("record"), passed_on=a.get("passed_on"), title=(a.get("title") or "")[:300],
                             summary=(a.get("summary") or None) and a["summary"][:400],
                             sections=list(a.get("sections") or [])[:10], url=a.get("url"),
                             codified=a.get("codified")))
    return out


def _amendment_warnings(texts: list[CodeText]) -> list[Warning]:
    out = []
    for t in texts:
        if t.amended_since:
            recs = ", ".join(a.record or "an ordinance" for a in t.amended_since)
            out.append(Warning(code="amended_since", must_say=(
                f"§{t.section} has been changed since this text's date by {recs}; the quoted text may be out of "
                "date. Link the ordinance and say so.")))
    return out


def _unavailable() -> Envelope:
    return Envelope(status="unavailable", facts=[Fact(kind="unknown", id="code", reason="code index unavailable")],
                    warnings=[Warning(code="unavailable", must_say=UNAVAILABLE)])


def clean_query(query: str | None, title: str | None, limit: int | None) -> tuple[str, str | None, int]:
    q = (query or "").strip()
    if len(q) < 2 or len(q) > 500:
        raise BadInput("query is 2 to 500 characters of plain words, e.g. 'ground floor residential in B3'.")
    t = None
    if title not in (None, ""):
        m = _TITLE_RE.match(str(title).strip())
        if not m:
            raise BadInput("title is a Municipal Code title number such as '17' (zoning) or '14B' (building).")
        t = m.group(1).upper()
    n = 3 if limit is None else int(limit)
    if not 1 <= n <= MAX_LIMIT:
        raise BadInput(f"limit is 1 to {MAX_LIMIT}.")
    return q, t, n


async def search_code(query: str | None, title: str | None = None, limit: int | None = None) -> Envelope:
    from backend.retrieval import vector_search

    q, t, n = clean_query(query, title, limit)
    try:
        hits = await vector_search.semantic_search(q, top_k=min(n * 4, 20) if t else n)
    except Exception:  # noqa: BLE001 — Qdrant or the embedding model: either way the code wasn't searched
        return _unavailable()
    if t:
        hits = [h for h in hits if (h.section or "").upper().startswith(f"{t}-")]
    hits = hits[:n]
    currency = F.code_currency_now()
    if not hits:
        where = f" in Title {t}" if t else ""
        return Envelope(status="not_found", facts=[Fact(kind="unknown", id="code", reason=f"no section matched{where}")],
                        warnings=[Warning(code="not_found", must_say=(
                            f"No section of the code text{where} matched this search. That is not proof the code is "
                            "silent; try other words or get_code_section with a section number."))],
                        code_current_through=currency)
    texts = []
    for h in hits:
        text = h.text or ""
        texts.append(CodeText(section=h.section, title=h.section_title or None, subsection=h.subsection,
                              text=text[:EXCERPT_CHARS], truncated=len(text) > EXCERPT_CHARS,
                              cross_references=list(h.cross_references or [])[:8],
                              amended_since=_amendments(h.section), url=F.AMERICAN_LEGAL))
    as_of = currency.date if currency else None
    facts = [Fact(kind="code_rule", id=f"code.{c.section}", section=c.section, as_of=as_of, value=c.title) for c in texts]
    warnings = [Warning(code="excerpts", must_say=(
        "These are excerpts ranked by similarity to the search, not a complete answer. Cite each section you use; "
        "get_code_section gives a section's full text."))] + _amendment_warnings(texts)
    sources = []
    for c in texts:
        if all(s.section != c.section for s in sources):
            sources.append(F.code_source(c.section, as_of))
    return Envelope(status="ok", facts=facts, warnings=warnings, sources=sources, code=texts,
                    code_current_through=currency)


def clean_section(section_id: str | None, start: int | None) -> tuple[str, int]:
    sid = re.sub(r"^§\s*", "", (section_id or "").strip())
    if not _SECTION_RE.match(sid) or len(sid) > 40:
        raise BadInput("section_id is a Municipal Code section number such as '17-3-0403' or '17-3-0403-A'.")
    s = 0 if start is None else int(start)
    if s < 0 or s > 2_000_000:
        raise BadInput("start is a character offset from an earlier result's next_start.")
    return sid, s


async def get_code_section(section_id: str | None, start: int | None = None) -> Envelope:
    from backend.retrieval import vector_search

    sid, s = clean_section(section_id, start)
    try:
        chunk = await vector_search.get_full_section(sid, raise_on_error=True)
    except Exception:  # noqa: BLE001
        return _unavailable()
    currency = F.code_currency_now()
    amended = _amendments(sid)
    if chunk is None:
        if amended:
            first = amended[0]
            reason = (f"§{sid} isn't in the published code text UrbanLayer uses yet; {first.record}, passed "
                      f"{first.passed_on}, added or changed it. Link the ordinance.")
        else:
            reason = f"§{sid} isn't in the code text UrbanLayer uses. Check the number, or search_code for it."
        return Envelope(status="not_found", facts=[Fact(kind="unknown", id=f"code.{sid}", reason=reason)],
                        warnings=[Warning(code="not_found", must_say=reason)], code_current_through=currency,
                        code=[CodeText(section=sid, text="", amended_since=amended, url=F.AMERICAN_LEGAL)] if amended
                        else None)
    full = chunk.text or ""
    part = full[s:s + SECTION_CHARS]
    more = s + SECTION_CHARS < len(full)
    text = CodeText(section=chunk.section or sid, title=chunk.section_title or None, subsection=chunk.subsection,
                    text=part, truncated=more or s > 0, next_start=s + SECTION_CHARS if more else None,
                    cross_references=list(chunk.cross_references or [])[:20], amended_since=amended,
                    url=F.AMERICAN_LEGAL)
    as_of = currency.date if currency else None
    warnings = _amendment_warnings([text])
    if more:
        warnings.append(Warning(code="continued", must_say=(
            f"This is characters {s:,}-{s + len(part):,} of {len(full):,}. Call get_code_section with "
            f"start={s + SECTION_CHARS} for the rest before saying what the section doesn't contain.")))
    return Envelope(status="ok", facts=[Fact(kind="code_rule", id=f"code.{text.section}", section=text.section,
                                             as_of=as_of, value=text.title)],
                    warnings=warnings, sources=[F.code_source(text.section, as_of)], code=[text],
                    code_current_through=currency)


def summary_text(env: Envelope) -> str:
    lines = []
    if env.status in ("unavailable", "not_found"):
        lines.append(env.warnings[0].must_say)
    for c in env.code or []:
        if c.text:
            lines.append(f"§{c.section} {c.title or ''}".strip())
    cc = env.code_current_through
    if cc and cc.date:
        since = (f"; {cc.title17_amendments_since} Title 17 amendments passed since"
                 if cc.title17_amendments_since is not None else "")
        lines.append(f"Code text current through {cc.date}{since}.")
    lines += [w.must_say for w in env.warnings if w.code not in ("unavailable", "not_found")]
    return "\n".join(lines)
