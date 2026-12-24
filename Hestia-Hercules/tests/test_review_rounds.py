

def test_every_record_of_the_owner_is_exported():
    """Runs and swims stayed on the old PC: a new kind is exported, or it is written here why not."""
    from app import main
    from app.core import domain
    runtime = {"adaptation", "reminder", "activity_nudge"}
    exported = {k for s in main.transfer.sections.values() for k in getattr(s, "kinds", [])}
    assert set(domain.NORMALIZERS) - runtime - exported == set()
