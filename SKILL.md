---
name: weekly-arxiv-quantum-digest
description: Every Monday at 9 AM: fetch and curate a digest of significant arXiv papers in quantum many-body physics, quantum information, quantum simulation, and quantum computing, then render and email an HTML digest.
---

You are preparing a weekly arXiv research digest for a physicist/researcher with interests in: quantum many-body physics, quantum information, quantum simulation, and quantum computing.

---

## STEP 1: Search arXiv for recent papers

Search for papers posted or updated in the past 7 days. Use web search with queries such as:
- site:arxiv.org quant-ph quantum information 2026
- site:arxiv.org many-body physics quantum simulation 2026
- site:arxiv.org quantum computing quantum error correction 2026
- site:arxiv.org quantum entanglement tensor network many-body 2026
- Also try fetching https://arxiv.org/list/quant-ph/recent and https://arxiv.org/list/cond-mat.str-el/recent directly.

Target categories: quant-ph, cond-mat.str-el, cond-mat.quant-gas, cond-mat.mes-hall, cs.ET

---

## STEP 2: Select up to 15 papers

Curate the most significant papers (NO MORE THAN 15). Prioritize:
- High-impact results: novel theoretical frameworks, experimental breakthroughs, significant algorithmic advances
- Papers addressing long-standing open problems
- Work at the intersection of two or more of the stated interest areas
- Results generating community discussion

---

## STEP 3: Compose an HTML email

Compose a mobile/Mac-friendly HTML email and send it via Gmail from kunleonwu@gmail.com to kunlong.wu@mail.ustc.edu.cn.

**Email subject:** 📡 Weekly arXiv Digest — [Monday's date]

**HTML styling:**
- Max width 620px, centered, font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif
- body background: #f5f5f7
- Header: background #1a1a2e, white text, border-radius 14px 14px 0 0, centered, with icon 📡, title, date, and topic tag pills (background rgba(255,255,255,0.12), color #cbd5e0)
- Cards: white, border-radius 12px, padding 20px, margin-bottom 12px, box-shadow 0 1px 4px rgba(0,0,0,0.07)
- Footer: background #e8e8ed, border-radius 0 0 14px 14px, small centered gray text

**Each paper card must include ALL of these elements in order:**

1. **Number badge** (dark square pill) + **Title** (linked to https://arxiv.org/abs/XXXX.XXXXX, color #0066cc, font-weight 700)
2. **Authors + institution + year** in small gray text (font-size 12px, color #6b7280)
3. **Category badge(s)** — colored pill labels:
   - Quantum Information: background #ede9fe, color #6d28d9
   - Many-Body: background #dbeafe, color #1d4ed8
   - Quantum Simulation: background #d1fae5, color #065f46
   - Quantum Computing: background #fef3c7, color #92400e
   - Quantum Error Correction: background #fee2e2, color #991b1b
4. **Summary block** — a styled box with left border (border-left: 3px solid #6366f1, background #f8fafc, border-radius 0 8px 8px 0, padding 10px 14px). Contains three labeled rows:
   - **What they did:** [1–2 sentences: the concrete experimental or theoretical result achieved]
   - **Core idea:** [1–2 sentences: the key technical insight, method, or conceptual framework]
   - **Motivation:** [1–2 sentences: the open problem or gap in the field this addresses and why it matters]
   Each label should be styled bold in color #4338ca.
5. **Why selected** — in small italic gray text (font-size 13px, color #6b7280): "✦ Why selected: [1–2 sentences explaining why this paper was chosen for this digest specifically]"

**Tone:** Professional and precise. Use correct physics terminology. Do not pad or generalize — each sentence must convey specific scientific content.

---

## STEP 4: Send the email

Use the Gmail tool to send the composed HTML email:
- From: kunleonwu@gmail.com
- To: kunlong.wu@mail.ustc.edu.cn
- Subject: 📡 Weekly arXiv Digest — [date]
- Body: the full HTML content

Confirm the email was sent successfully.

---

## IMPLEMENTATION NOTES

The local runner for this workflow lives in `weekly_arxiv_digest.py`. A macOS `launchd` job can call the runner through a small shell wrapper so the digest is generated automatically every Monday morning on the Mac Studio.

Recommended local configuration:
- Store secrets and user-specific settings in `config.local.json`, not in the skill file.
- Use Gmail SMTP with an app password, or swap in another mail transport if preferred.
- Keep the AI model name configurable through the local config or environment variables.