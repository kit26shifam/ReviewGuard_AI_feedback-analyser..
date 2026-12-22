"""Realistic sample dataset for exploring ReviewGuard AI without external files."""

from __future__ import annotations

from .models import RawReviewInput


SAMPLE_PROJECT_DEFAULTS = {
    "name": "PulseDesk Competitive & Integrity Audit",
    "brand_name": "PulseDesk",
    "category": "Customer Support SaaS",
    "competitors": ["TicketFlow", "HelpGrid"],
}


def build_sample_reviews(
    brand_name: str = "PulseDesk",
    competitors: list[str] | None = None,
) -> list[RawReviewInput]:
    """Generate realistic multi-brand reviews including organic feedback and suspicious bursts."""
    comps = [c.strip() for c in (competitors or ["TicketFlow", "HelpGrid"]) if c.strip()]
    comp_a = comps[0] if len(comps) >= 1 else "TicketFlow"
    comp_b = comps[1] if len(comps) >= 2 else "HelpGrid"

    return [
        # --- Organic PulseDesk reviews (positive, mixed, constructive requests) ---
        RawReviewInput(
            "Switched our 18-person support team to {brand} last month. Ticket routing automation cut first-response time in half, and onboarding took less than a day.",
            5,
            "2026-11-02",
            "G2",
            "{brand}",
            "rev_m_chen",
        ),
        RawReviewInput(
            "Clean interface and very fast search across old customer conversations. Support chat answered our SSO setup question in 10 minutes.",
            5,
            "2026-11-04",
            "Capterra",
            "{brand}",
            "rev_d_okafor",
        ),
        RawReviewInput(
            "Love the macro builder and Slack alerts, though I wish {brand} had deeper two-way Jira syncing so engineers do not miss bug updates.",
            4,
            "2026-11-06",
            "G2",
            "{brand}",
            "rev_s_patel",
        ),
        RawReviewInput(
            "Reliable uptime so far and agents picked up the UI immediately. Pricing feels fair for mid-size teams, though the custom SLA rules could be more flexible.",
            4,
            "2026-11-09",
            "Trustpilot",
            "{brand}",
            "rev_l_garcia",
        ),
        RawReviewInput(
            "Great desktop web app, fast keyboard shortcuts, and helpful live support. Mobile push notifications sometimes arrive a few minutes late.",
            4,
            "2026-11-12",
            "App Store",
            "{brand}",
            "rev_k_williams",
        ),
        RawReviewInput(
            "Billing seat changes were confusing during our annual renewal and the invoice PDF lacks PO numbers. Product itself works smoothly.",
            3,
            "2026-11-14",
            "Trustpilot",
            "{brand}",
            "rev_r_hansen",
        ),
        RawReviewInput(
            "We migrated 40k tickets into {brand} without losing attachments. Would love a native dark mode and better custom dashboard exports.",
            5,
            "2026-11-16",
            "G2",
            "{brand}",
            "rev_a_kowalski",
        ),
        RawReviewInput(
            "Auto-tagging saves our team hours every week. Please add multi-brand WhatsApp routing on the Growth plan instead of Enterprise only.",
            4,
            "2026-11-18",
            "Capterra",
            "{brand}",
            "rev_t_nguyen",
        ),
        RawReviewInput(
            "Setup was straightforward and the knowledge base widget looks modern. Occasional lag when exporting CSV reports over 20,000 rows.",
            4,
            "2026-11-21",
            "G2",
            "{brand}",
            "rev_j_morales",
        ),
        RawReviewInput(
            "Good core ticketing, but API rate limits hit us during nightly warehouse syncs. Support offered a temporary bump quickly.",
            3,
            "2026-11-24",
            "G2",
            "{brand}",
            "rev_b_foster",
        ),
        RawReviewInput(
            "Customer service from {brand} actually reads our bug reports and ships fixes. Easily our smoothest SaaS rollout this year.",
            5,
            "2026-11-27",
            "Trustpilot",
            "{brand}",
            "rev_e_park",
        ),
        RawReviewInput(
            "Helpful shared inbox and collision detection prevents duplicate replies. Wish the mobile app supported offline drafts.",
            4,
            "2026-12-01",
            "App Store",
            "{brand}",
            "rev_n_alvarez",
        ),
        RawReviewInput(
            "Solid reliability during Black Friday traffic spikes—zero dropped webhooks or downtime.",
            5,
            "2026-12-07",
            "G2",
            "{brand}",
            "rev_p_turner",
        ),
        RawReviewInput(
            "We need more granular role permissions for seasonal contractors, otherwise daily ticket triage is great.",
            4,
            "2026-12-10",
            "Capterra",
            "{brand}",
            "rev_h_lin",
        ),

        # --- Competitor A (TicketFlow): strong enterprise analytics, weak support speed & pricing ---
        RawReviewInput(
            "{comp_a} has powerful enterprise reporting and custom SQL metrics, which our VP loves.",
            4,
            "2026-11-03",
            "G2",
            "{comp_a}",
            "rev_tf_01",
        ),
        RawReviewInput(
            "Pricing jumped 45% at renewal and essential features like SSO and audit logs are locked behind the most expensive tier.",
            2,
            "2026-11-05",
            "G2",
            "{comp_a}",
            "rev_tf_02",
        ),
        RawReviewInput(
            "Ticket search takes 8-10 seconds to return results and the admin settings panel feels cluttered and confusing for new managers.",
            2,
            "2026-11-08",
            "Capterra",
            "{comp_a}",
            "rev_tf_03",
        ),
        RawReviewInput(
            "Submitted a P1 billing outage ticket to {comp_a} support and waited four days for a copy-pasted reply. Very frustrating.",
            1,
            "2026-11-11",
            "Trustpilot",
            "{comp_a}",
            "rev_tf_04",
        ),
        RawReviewInput(
            "Great compliance certifications and deep Salesforce connector, though onboarding took six weeks with paid consultants.",
            3,
            "2026-11-15",
            "G2",
            "{comp_a}",
            "rev_tf_05",
        ),
        RawReviewInput(
            "Too expensive for growing teams. Every small add-on—AI summaries, CSAT surveys, sandbox—costs extra per seat.",
            2,
            "2026-11-19",
            "Trustpilot",
            "{comp_a}",
            "rev_tf_06",
        ),
        RawReviewInput(
            "Dashboard charts look detailed, but customer support responsiveness has gone downhill since last quarter.",
            2,
            "2026-11-23",
            "Capterra",
            "{comp_a}",
            "rev_tf_07",
        ),
        RawReviewInput(
            "UI feels sluggish when switching between queues and the mobile app crashes on iOS when opening attachments.",
            2,
            "2026-12-02",
            "App Store",
            "{comp_a}",
            "rev_tf_08",
        ),
        RawReviewInput(
            "Strong enterprise permissions and custom SLA escalation matrices, if you have the budget and dedicated admin.",
            4,
            "2026-12-08",
            "G2",
            "{comp_a}",
            "rev_tf_09",
        ),

        # --- Suspicious 5-star hype burst on Competitor A (Nov 28 - Nov 29) ---
        RawReviewInput(
            "Best support platform ever made! Five stars! Must buy immediately for every business!",
            5,
            "2026-11-28",
            "Trustpilot",
            "{comp_a}",
            "promo_acct_101",
        ),
        RawReviewInput(
            "Best support platform ever made! Five stars! Must buy right now for every business!",
            5,
            "2026-11-28",
            "Trustpilot",
            "{comp_a}",
            "promo_acct_102",
        ),
        RawReviewInput(
            "Best support platform ever made! 5 stars! Must buy immediately for any business!",
            5,
            "2026-11-29",
            "Trustpilot",
            "{comp_a}",
            "promo_acct_103",
        ),
        RawReviewInput(
            "Amazing incredible software A+++ changed my life best product in the world!",
            5,
            "2026-11-29",
            "Trustpilot",
            "{comp_a}",
            "promo_acct_101",
        ),

        # --- Competitor B (HelpGrid): affordable pricing, weak reliability/integrations/UX ---
        RawReviewInput(
            "{comp_b} is budget-friendly for a 5-person startup and easy to launch a basic email inbox.",
            4,
            "2026-11-03",
            "Capterra",
            "{comp_b}",
            "rev_hg_01",
        ),
        RawReviewInput(
            "Email sync breaks twice a week and duplicate tickets appear randomly. Reliability is a real headache.",
            2,
            "2026-11-07",
            "Trustpilot",
            "{comp_b}",
            "rev_hg_02",
        ),
        RawReviewInput(
            "No webhooks or REST API for order lookups, so our agents keep copying IDs manually between tabs.",
            2,
            "2026-11-13",
            "G2",
            "{comp_b}",
            "rev_hg_03",
        ),
        RawReviewInput(
            "Interface looks like it has not been updated in years and bulk actions time out over 50 tickets.",
            2,
            "2026-11-17",
            "G2",
            "{comp_b}",
            "rev_hg_04",
        ),
        RawReviewInput(
            "Affordable entry tier, and live chat widget works okay, though reporting is extremely basic.",
            3,
            "2026-11-22",
            "Capterra",
            "{comp_b}",
            "rev_hg_05",
        ),
        RawReviewInput(
            "Support team is friendly, but missing Slack integration and poor mobile notifications make on-call rotations tough.",
            2,
            "2026-11-26",
            "App Store",
            "{comp_b}",
            "rev_hg_06",
        ),
        RawReviewInput(
            "Had two unplanned outages this month right during business hours with little status page communication.",
            1,
            "2026-12-06",
            "Trustpilot",
            "{comp_b}",
            "rev_hg_07",
        ),

        # --- Suspicious 1-star review-bombing burst targeting PulseDesk (Dec 3 - Dec 5) ---
        RawReviewInput(
            "Terrible broken software, total scam and worst customer service ever. Do not waste your money.",
            1,
            "2026-12-03",
            "Trustpilot",
            "{brand}",
            "anon_9901",
        ),
        RawReviewInput(
            "Terrible broken software, total scam and worst customer service ever. Never waste your money.",
            1,
            "2026-12-03",
            "Trustpilot",
            "{brand}",
            "anon_9902",
        ),
        RawReviewInput(
            "Terrible broken software, complete scam and worst customer service ever. Do not waste money.",
            1,
            "2026-12-03",
            "Trustpilot",
            "{brand}",
            "anon_9903",
        ),
        RawReviewInput(
            "Awful garbage product, completely broken and useless support. Zero stars if possible.",
            1,
            "2026-12-03",
            "Trustpilot",
            "{brand}",
            "anon_9904",
        ),
        RawReviewInput(
            "Terrible broken software, total scam and worst customer service ever. Do not waste your money.",
            1,
            "2026-12-04",
            "Trustpilot",
            "{brand}",
            "anon_9901",
        ),
        RawReviewInput(
            "Awful garbage product, completely broken and useless support. Would give zero stars if possible.",
            1,
            "2026-12-04",
            "Trustpilot",
            "{brand}",
            "anon_9905",
        ),
        RawReviewInput(
            "Worst app ever made! Total ripoff, broken everything, avoid at all costs!!",
            1,
            "2026-12-04",
            "Trustpilot",
            "{brand}",
            "anon_9906",
        ),
        RawReviewInput(
            "Worst app ever made! Total ripoff, everything broken, avoid at all costs!!",
            1,
            "2026-12-04",
            "G2",
            "{brand}",
            "anon_9907",
        ),
        RawReviewInput(
            "Terrible broken platform, total scam and worst customer service ever. Save your money.",
            1,
            "2026-12-05",
            "Trustpilot",
            "{brand}",
            "anon_9908",
        ),
        RawReviewInput(
            "Garbage software! Total scam! Do not buy this broken tool ever!",
            1,
            "2026-12-05",
            "Trustpilot",
            "{brand}",
            "anon_9909",
        ),
        RawReviewInput(
            "Awful garbage tool, completely broken and useless support. Zero stars if possible.",
            1,
            "2026-12-05",
            "Trustpilot",
            "{brand}",
            "anon_9910",
        ),
    ]


def materialize_sample_reviews(
    brand_name: str, competitors: list[str]
) -> list[RawReviewInput]:
    comps = [c.strip() for c in competitors if c.strip()]
    comp_a = comps[0] if len(comps) >= 1 else "TicketFlow"
    comp_b = comps[1] if len(comps) >= 2 else "HelpGrid"
    raw = build_sample_reviews(brand_name=brand_name, competitors=comps)
    out: list[RawReviewInput] = []
    for item in raw:
        out.append(
            RawReviewInput(
                review_text=item.review_text.format(
                    brand=brand_name, comp_a=comp_a, comp_b=comp_b
                ),
                rating=item.rating,
                review_date=item.review_date,
                source=item.source,
                product_brand=item.product_brand.format(
                    brand=brand_name, comp_a=comp_a, comp_b=comp_b
                ),
                reviewer_id=item.reviewer_id,
            )
        )
    return out
