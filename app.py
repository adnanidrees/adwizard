import os, time, json, urllib.parse
import streamlit as st

# ---- Secrets → ENV bridge ----
try:
    os.environ.setdefault("OPENAI_API_KEY", st.secrets.get("OPENAI_API_KEY", ""))
except Exception:
    pass

st.set_page_config(page_title="AdWizard — AI Ad Creative", page_icon="🎯", layout="wide")
st.title("🎯 AdWizard — AI Ad Creative + Copy (FB/IG/TikTok/Google)")

st.caption("Enter brand details → generate 6 punchy ad variants (headline + primary text + CTA). \
Includes UTM builder + TXT/CSV export. Roman Urdu + English mix.")


# ---------- Helpers ----------
def call_openai(prompt: str, system: str = "", temperature: float = 0.7, max_tokens: int = 700):
    """OpenAI call with light retry. Falls back to simple template if key missing."""
    key = os.getenv("OPENAI_API_KEY") or st.session_state.get("OPENAI_API_KEY", "")
    if not key:
        return None, "Missing OPENAI_API_KEY"
    try:
        from openai import OpenAI, RateLimitError
        client = OpenAI(api_key=key)
        delay = 1.0
        last = None
        for _ in range(5):
            try:
                r = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                text = (r.choices[0].message.content or "").strip()
                return text, None
            except RateLimitError as e:
                last = str(e); time.sleep(delay); delay = min(delay * 1.8, 12)
        return None, last or "Rate limit"
    except Exception as e:
        return None, str(e)


def parse_variants(raw: str):
    """
    Expect bullet-ish output; try to split into up to 6 structured variants:
    Headline, Primary text, CTA
    """
    if not raw:
        return []
    # Split by blank lines or bullets
    chunks = [c.strip("- •\n\r\t ") for c in raw.split("\n\n") if c.strip()]
    # If the model returned a single big blob, also split by lines starting with numbers/bullets
    if len(chunks) < 3:
        lines = [l.strip() for l in raw.splitlines() if l.strip()]
        current = []
        grouped = []
        for l in lines:
            if l[:2].isdigit() or l.startswith(("- ", "• ")):
                if current: grouped.append("\n".join(current).strip())
                current = [l]
            else:
                current.append(l)
        if current: grouped.append("\n".join(current))
        if len(grouped) >= len(chunks):
            chunks = grouped

    variants = []
    for c in chunks[:6]:
        # naive extraction
        headline = ""
        body = ""
        cta = ""
        # Try splitting by labels if present
        parts = [p.strip() for p in c.replace("Headline:", "H:").replace("Primary Text:", "B:").replace("Body:", "B:").replace("CTA:", "C:").split("\n") if p.strip()]
        for p in parts:
            if p.lower().startswith(("h:", "headline")):
                headline = p.split(":", 1)[-1].strip()
            elif p.lower().startswith(("b:", "primary", "body")):
                body = p.split(":", 1)[-1].strip()
            elif p.lower().startswith(("c:", "cta")):
                cta = p.split(":", 1)[-1].strip()

        if not headline or not body:
            # fallback: first sentence as headline, rest body
            first_line, *rest = c.splitlines()
            headline = headline or first_line.strip("- •0123456789. ").strip()
            body = body or " ".join(rest).strip()
        if not cta:
            # gentle defaults
            cta = "Shop Now" if st.session_state.get("goal") in ("Sales", "Leads") else "Learn More"

        variants.append({"headline": headline[:90], "body": body[:280], "cta": cta[:30]})
    return variants


def build_utm(url, source, medium, campaign, content=""):
    if not url:
        return ""
    q = {
        "utm_source": source or "",
        "utm_medium": medium or "",
        "utm_campaign": campaign or "",
    }
    if content:
        q["utm_content"] = content
    sep = "&" if ("?" in url) else "?"
    return url + sep + urllib.parse.urlencode({k:v for k,v in q.items() if v})


# ---------- Sidebar (controls) ----------
with st.sidebar:
    st.header("Settings")
    st.session_state["OPENAI_API_KEY"] = st.text_input("OPENAI_API_KEY", os.getenv("OPENAI_API_KEY", ""), type="password")
    platforms = st.multiselect("Platforms", ["Facebook", "Instagram", "TikTok", "Google"], ["Facebook", "Instagram"])
    tone = st.selectbox("Tone", ["Friendly", "Premium", "Funny", "Bold", "Direct"], index=0)
    segments = st.slider("Variants", 3, 6, 6)
    st.caption("Tip: Button ko spam na karein; rate-limit bach jata hai.")


# ---------- Input form ----------
colA, colB = st.columns([2,1])
with colA:
    brand = st.text_input("Brand / Offer", placeholder="e.g., TickCom Winter Sale")
    audience = st.text_input("Audience (who?)", placeholder="e.g., Students, new moms, sneakerheads…")
    goal = st.selectbox("Goal", ["Sales", "Leads", "Awareness"])
    st.session_state["goal"] = goal
    unique_value = st.text_area("USP / Features", placeholder="Key benefits, discounts, fast delivery, cash on delivery, etc.")
    landing_url = st.text_input("Landing URL (optional for UTM)", placeholder="https://example.com/offer")

with colB:
    budget_hint = st.text_input("Offer highlight (optional)", placeholder="e.g., 50% OFF, Free Delivery")
    hashtags = st.text_input("Hashtags (optional)", placeholder="#sale #winter #pakistan")
    campaign_name = st.text_input("UTM Campaign (optional)", placeholder="winter_sale_2025")


# ---------- Generate button ----------
if st.button("⚡ Generate Ad Variants", type="primary", use_container_width=True):
    if not brand or not audience:
        st.error("Brand & Audience required."); st.stop()

    prompt = f"""
You're an expert performance marketer for SMBs in Pakistan. Create EXACTLY {segments} ad variants
for these platforms: {", ".join(platforms)}.
Each variant MUST include: Headline (<= 70 chars), Primary Text (<= 280 chars), CTA.
Language mix: Roman Urdu + English. Tone: {tone}. Goal: {goal}.
Brand/Offer: {brand}
Audience: {audience}
USP/Features: {unique_value or "—"}
Optional highlight: {budget_hint or "—"}
Hashtags (if natural): {hashtags or "—"}
Return variants clearly separated (blank line) with labels (Headline, Primary, CTA) if possible.
    """.strip()

    with st.spinner("Thinking…"):
        text, err = call_openai(prompt, system="You write punchy, brand-safe ad copy that converts.")
    if err:
        st.warning(f"AI fallback in use: {err}")
        # simple template fallback
        text = ""
        for i in range(1, segments+1):
            text += f"""Headline: {brand} — {budget_hint or "Great deal"}
Primary: {audience} ke liye perfect! {unique_value or "Top quality, fast delivery"}. {hashtags or ""}
CTA: {"Shop Now" if goal in ("Sales","Leads") else "Learn More"}

"""

    variants = parse_variants(text)
    if not variants:
        st.error("Could not parse variants. Try again with more details."); st.stop()

    st.success(f"Generated {len(variants)} variants.")
    # show table
    for i, v in enumerate(variants, 1):
        with st.expander(f"Variant {i}"):
            st.markdown(f"**Headline:** {v['headline']}")
            st.markdown(f"**Primary:** {v['body']}")
            st.markdown(f"**CTA:** {v['cta']}")
            if landing_url or campaign_name:
                utm = build_utm(
                    landing_url or "",
                    source=(platforms[0] if platforms else "social"),
                    medium="cpc",
                    campaign=campaign_name or "adwizard",
                    content=f"v{i}"
                )
                if utm:
                    st.code(utm, language="text")

    # downloads
    txt_lines = []
    csv_rows = []
    for i, v in enumerate(variants, 1):
        txt_lines.append(f"Variant {i}\nHeadline: {v['headline']}\nPrimary: {v['body']}\nCTA: {v['cta']}\n")
        csv_rows.append({"variant": i, "headline": v["headline"], "primary": v["body"], "cta": v["cta"]})

    txt_out = "\n".join(txt_lines)
    st.download_button("⬇️ Download TXT", txt_out.encode("utf-8"), "ad_variants.txt")

    try:
        import pandas as pd
        import io
        df = pd.DataFrame(csv_rows)
        buf = io.BytesIO()
        df.to_csv(buf, index=False, encoding="utf-8")
        st.download_button("⬇️ Download CSV", buf.getvalue(), "ad_variants.csv", "text/csv")
    except Exception:
        pass


# ---------- Footer ----------
st.markdown("---")
st.caption("Tip: Ad copy ko platform ke spec ke mutabiq tweak karein (FB=primary text; Google=Headlines/Descriptions).")
