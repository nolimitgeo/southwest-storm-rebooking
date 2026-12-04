"""Ask the model for suggestions ahead of time, so the agent page loads at once.

    .venv/bin/python -m app.prepare_suggestions

Only bookings without a usable model suggestion are asked about, so it is safe
to run again after a failure. OpenRouter's free models allow 50 calls a day and
failed calls count, so it stops at the first OpenRouter error.
"""

from __future__ import annotations

import sys

from dotenv import load_dotenv

from .advisor import BATCH_SIZE, ModelCallError, suggest_batch
from .model_config import ModelSettings
from .repository import SupabaseRepository
from .waiting import waiting_booking, without_confirmed_seats


def main() -> int:
    load_dotenv()
    settings = ModelSettings.from_env()
    repo = SupabaseRepository.from_env()

    confirmations = repo.list_confirmations()
    confirmed = {c.booking_id for c in confirmations}
    flights = without_confirmed_seats(repo.list_flights(), confirmations)
    saved = {s.booking_id: s for s in repo.list_saved_suggestions()}
    todo = [
        b for b in repo.list_bookings()
        if b.booking_id not in confirmed
        and waiting_booking(b, flights, saved.get(b.booking_id)).suggested_by == "rules"
    ]
    print(f"{len(todo)} bookings need a suggestion.")

    done = 0
    for start in range(0, len(todo), BATCH_SIZE):
        bookings = todo[start : start + BATCH_SIZE]
        try:
            answers = suggest_batch(settings, bookings, flights)
        except ModelCallError as exc:
            print(f"Stopped: {exc}\nSaved {done} so far. Run this again to continue.")
            return 1
        repo.save_suggestions(answers)
        done += len(answers)
        print(f"{start + len(bookings)}/{len(todo)} asked, {done} saved")
    if done < len(todo):
        print(f"{len(todo) - done} had no usable answer. Run this again to retry them.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
