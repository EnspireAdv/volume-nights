"""Fills the nights ahead by itself: reads official calendars, keeps what an adult could walk into tonight, and writes the nights.

    python3 -m gather find      looks for places to go out on the open map and notes which of them publish a calendar
    python3 -m gather nights    reads every calendar in sources/ and writes the nights the app shows

Run from app/tools. Only the title, time, place, price and link of an event are kept, never its description or pictures.
"""
