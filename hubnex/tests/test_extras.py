"""The house reminders, mail follow-up, second mailbox, later checks and documents."""

from datetime import datetime, timedelta
from email.message import EmailMessage

import pytest

from hubnex.config import MailSettings
from hubnex.context import ORIGIN
from hubnex.integrations.mail import MailClient
from hubnex.integrations.mailboxes import BOX, Mailboxes
from hubnex.scheduler import Scheduler
from hubnex.tools import REGISTRY, ToolContext
from tests.conftest import FakeTeam, response, text_block
from tests.test_alerts import house, pushes, st  # noqa: F401
from tests.test_team import FakeMail, with_mail


def watts(value, **kw):
    return st(str(value), unit_of_measurement="W", **kw)


async def test_a_weak_panel_is_reported_once_a_day_per_side(house):  # noqa: F811
    hq, team, calls, at = house
    for i in range(1, 5):
        hq.watcher.states[f"sensor.panel_a{i}_power"] = watts(200)
        hq.watcher.states[f"sensor.panel_v{i}_power"] = watts(60)  # the other side is just darker
    hq.watcher.states["sensor.panel_a2_power"] = watts(20)
    await hq.alerts.tick()
    assert not pushes(calls)
    at(61)
    await hq.alerts.tick()
    [push] = pushes(calls)
    assert "20 W / 200 W" in push[2]["message"] and "v1" not in push[2]["message"]
    hq.watcher.states["sensor.panel_a2_power"] = watts(200)
    await hq.alerts.tick()
    assert not pushes(calls, "clear"), "a reminder stays on the phone"


async def test_no_panel_warning_in_the_dark(house):  # noqa: F811
    hq, team, calls, at = house
    for i, value in enumerate((12, 10, 0, 11), 1):
        hq.watcher.states[f"sensor.panel_a{i}_power"] = watts(value)
    await hq.alerts.tick()
    at(90)
    await hq.alerts.tick()
    assert not pushes(calls)


async def test_washing_machine_finished(house):  # noqa: F811
    hq, team, calls, at = house
    hq.watcher.states["sensor.wasmachine_vermogen"] = watts(900)
    await hq.alerts.tick()
    at(45)
    await hq.alerts.tick()
    hq.watcher.states["sensor.wasmachine_vermogen"] = watts(1)
    at(46)
    await hq.alerts.tick()
    at(50)
    await hq.alerts.tick()
    assert not pushes(calls), "a pause in the programme is not the end"
    at(57)
    await hq.alerts.tick()
    [push] = pushes(calls)
    assert "wasmachine" in push[2]["message"].lower()
    at(58)
    await hq.alerts.tick()
    assert len(pushes(calls)) == 1


async def test_surplus_only_once_a_day(house):  # noqa: F811
    hq, team, calls, at = house
    hq.watcher.states["sensor.power_produced"] = st("2.4", unit_of_measurement="kW")
    await hq.alerts.tick()
    at(11)
    await hq.alerts.tick()
    assert len(pushes(calls)) == 1
    hq.watcher.states["sensor.power_produced"]["state"] = "0"
    await hq.alerts.tick()
    hq.watcher.states["sensor.power_produced"]["state"] = "2.4"
    at(90)
    await hq.alerts.tick()
    at(105)
    await hq.alerts.tick()
    assert len(pushes(calls)) == 1


def mail_row(uid, since, subject="Offerta"):
    return {"uid": uid, "from": "Cliente", "subject": subject, "since": since.isoformat()}


async def test_mail_reminder_on_working_days_until_answered(house):  # noqa: F811
    hq, team, calls, at = house
    desk = with_mail(hq)
    monday = datetime(2026, 11, 9, 11, 5, tzinfo=hq.tz)
    desk.waiting = {"5": mail_row(5, monday - timedelta(days=1))}
    desk._waiting_loaded = True
    hq.now = lambda: monday
    await hq.alerts.tick()
    [push] = pushes(calls)
    assert "Cliente: Offerta" in push[2]["message"]
    hq.now = lambda: monday + timedelta(days=5)  # Saturday
    await hq.alerts.tick()
    assert len(pushes(calls)) == 1

    desk.client.handled = lambda uids: set(uids)  # answered in another mail program
    await desk.refresh_waiting()
    assert desk.waiting == {} and await hq.store.get("mail_waiting") == {}


def test_answered_flags_are_read_from_the_server():
    client = MailClient(MailSettings(user="a@b.c"))

    class Conn:
        def select(self, *a, **k): pass
        def logout(self): pass
        def uid(self, *a):
            return "OK", [b"1 (UID 10 FLAGS (\\Seen))", b"2 (UID 11 FLAGS (\\Seen \\Answered))"]

    client._imap = lambda: Conn()
    assert client.handled([10, 11, 12]) == {11, 12}  # 11 answered, 12 gone from the inbox


def test_a_new_mail_needs_real_addresses():
    client = MailClient(MailSettings(user="ik@example.com", signature="Nico"))
    msg = client.build_new("jan@example.com; Piet <piet@example.com>", "Hallo\r\nBcc: x@y.z", "Dag")
    assert msg["To"] == "jan@example.com, Piet <piet@example.com>"
    assert msg["Subject"] == "Hallo Bcc: x@y.z" and msg["Bcc"] is None
    assert "Nico" in msg.get_content()
    for bad in ("", "jan", "jan@", "a@b.c, nonsense"):
        with pytest.raises(ValueError):
            client.build_new(bad, "x", "y")


async def test_draft_of_a_new_mail_is_sent_only_after_approval(make_hq):
    hq = make_hq([], team=FakeTeam())
    desk = with_mail(hq)
    real = MailClient(MailSettings(user="ik@example.com"))
    desk.client.build_new = real.build_new
    await desk.compose("jan@example.com", "Afspraak", "Dag Jan")
    assert desk.client.sent == []
    await desk.finish(1, "send")
    [msg] = desk.client.sent
    assert msg["To"] == "jan@example.com" and msg["Subject"] == "Afspraak"


class Box(FakeMail):
    def __init__(self, user, date):
        super().__init__()
        self.cfg = MailSettings(user=user)
        self.date = date
        self.marked = []

    def list_emails(self, only_unread=False, limit=10):
        return [{"uid": 7, "data": self.date, "oggetto": self.cfg.user}]

    def handled(self, uids):
        return {u for u in uids if u == 7}

    def mark_answered(self, uid):
        self.marked.append(uid)


def test_two_mailboxes_keep_their_own_uids():
    work, home = Box("werk@a.nl", "01/12/2026 10:00"), Box("prive@b.nl", "02/12/2026 09:00")
    both = Mailboxes([work, home])
    rows = both.list_emails()
    assert [(r["uid"], r["casella"]) for r in rows] == [(BOX + 7, "prive@b.nl"), (7, "werk@a.nl")]
    assert both.get_email(BOX + 42)["casella"] == "prive@b.nl"
    assert both.handled([7, BOX + 8]) == {7}
    both.mark_answered(BOX + 3)
    assert home.marked == [3] and work.marked == []
    msg = EmailMessage()
    msg["From"] = "Nico <prive@b.nl>"
    both.send(msg)
    assert home.sent and not work.sent


async def test_a_later_check_runs_once_and_cannot_act(make_hq):
    hq = make_hq([response([text_block("De garage is dicht.")], "end_turn")], team=FakeTeam())
    ctx = ToolContext(hq, "jarvis", None)
    await REGISTRY["followup_add"].handler(ctx, {"minuti": 10, "compito": "garage dicht?"})
    scheduler = Scheduler(hq)
    await scheduler.check_followups(hq.now())
    assert not hq._background
    await scheduler.check_followups(hq.now() + timedelta(minutes=11))
    for task in list(hq._background):
        await task
    assert any("De garage is dicht." in p["text"] for p in hq.team.posts)
    assert await hq.store.get("followups") == []


async def test_a_check_cannot_plan_another_and_notify_reaches_the_phone(house):  # noqa: F811
    hq, team, calls, at = house
    token = ORIGIN.set("routine")
    try:
        await REGISTRY["followup_add"].handler(ToolContext(hq, "jarvis", None), {"minuti": 1, "compito": "x"})
    finally:
        ORIGIN.reset(token)
    assert await hq.store.get("followups") is None
    hq.team = None  # no Telegram
    await hq.notify("Klaar")
    [push] = pushes(calls)
    assert push[2]["message"] == "Klaar"


async def test_documents_are_searched_and_stay_in_their_folder(settings, tmp_path):
    settings.agents_file = str(tmp_path / "agents.yaml")
    folder = tmp_path / "documenten"
    folder.mkdir()
    (folder / "vaatwasser.txt").write_text("Bon van 3 maart 2025. Vaatwasser, garantie 5 jaar.", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("vaatwasser geheim", encoding="utf-8")

    class HQ:
        pass

    hq = HQ()
    hq.settings = settings
    ctx = ToolContext(hq, "jarvis", None)
    found = await REGISTRY["doc_search"].handler(ctx, {"testo": "garantie vaatwasser"})
    assert [h["file"] for h in found["risultati"]] == ["vaatwasser.txt"]
    assert await REGISTRY["doc_read"].handler(ctx, {"file": "../secret.txt"}) == "Documento non trovato."
