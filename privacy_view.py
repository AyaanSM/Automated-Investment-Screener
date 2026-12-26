"""The Privacy page: what is collected, where it goes and how to have it deleted.

Keep it true. A change to what the app stores, or to a company it relies on, belongs here in the same pull request,
with a new date. The parts about accounts appear once sign-in is set up.
"""

import streamlit as st

import account
import blocks
import country_choice
import tool_data
from settings import BRAND

UPDATED = "December 26, 2026"
HOST = "streamlit"  # who runs the website. fast_site/build.py sets another one for its pages, which are drawn in the visitor's own browser
HOSTS = {
    "streamlit": "- **Streamlit**, part of Snowflake, runs this website in the United States. Like any host it sees your IP address and browser type, and it counts visits.\n"
                 "- **Google Fonts** supplies the lettering, so Google sees your IP address when a page loads.\n",
    "cloudflare": "- **Cloudflare** runs this website from data centers around the world. Like any host it sees your IP address and browser type, and it counts visits.\n",
    "github": "- **GitHub**, part of Microsoft, runs this website. Like any host it sees your IP address and browser type.\n",
}


def draw_privacy():
    accounts, served = account.is_set_up(), HOST == "streamlit"
    with blocks.block("intro"):
        tool_data.page_title("Privacy", f"What {BRAND} knows about you, where it is kept, and how to remove it. In effect since {UPDATED}.")
    with blocks.block("browser", "Kept in your browser only"):
        st.markdown(
            "Your portfolio, watchlist, saved screens, recent searches and chart settings are saved by your own browser. "
            + ("While you use a page, our server works with them to draw it, and forgets them when your visit ends." if served else "The pages that use them are drawn in your browser too, so they are never sent to us.")
            + " We keep no copy and can't look them up."
            + (" If you pick a country, a cookie remembers it for a year." if len(country_choice.available()) > 1 else "")
            + "\n\nIf you add holdings from a screenshot, your own browser reads the picture, and the picture is never sent to us or anyone else."
            + (" Our server gets the words and numbers in it, with long numbers such as an account number left out, only to fill in your list." if served else "")
        )
        tool_data.link_to("Account", "Remove them from this browser")
    if accounts:
        google, apple = "google" in account.ways(), "apple" in account.ways()
        others = " or ".join(["Google"] * google + ["Apple"] * apple)
        with blocks.block("accounts", "Kept if you create an account"):
            st.markdown(
                "- **What:** your name, email address and profile picture address, how you sign in, and the times and internet addresses (IP) you "
                "signed in from.\n"
                "- **Where:** with [Auth0](https://auth0.com), a sign-in company owned by Okta, on our behalf. If you choose a password, Auth0 stores it "
                "in scrambled form. We never see it.\n"
                + (f"- **{others}:** if you sign in that way, they tell Auth0 your name and email address, and they learn that you use {BRAND}.\n" if others else "")
                + "- **Why:** only to know that you have an account, and to answer you if you write to us.\n"
                "- **How long:** until you delete it. A cookie keeps you signed in for up to 30 days, or until you sign out."
            )
            tool_data.link_to("Account", "See or delete your account")
    with blocks.block("others", "Who else is involved"):
        st.markdown(
            f"{HOSTS[HOST]}- We don't sell or rent personal information, and there are no ads. {BRAND} doesn't follow you to other websites, so a browser's "
            "\"do not track\" setting changes nothing here."
        )
    with blocks.block("rights", "Your choices"):
        st.markdown(
            ("- You can see your details and delete your account on the Account page at any time, wherever you live.\n" if accounts else "")
            + ("- Accounts are for people aged 13 and over. If a younger child made one, tell us and we'll delete it.\n" if accounts else "")
            + "- If this page changes in a way that matters, the new version and its date appear here"
            + (" before it takes effect.\n" if accounts else ".\n")
            + (f"- Questions, corrections or requests: {account.contact()}" if account.contact() else "")
        )
