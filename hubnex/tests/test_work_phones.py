from hubnex.config import _phones
from tests.conftest import response, text_block, tool_block


def test_phone_names_become_notify_services():
    assert _phones("Nico, notify.mobile_app_ipad_van_nico; mobile_app_x") == [
        "mobile_app_nico", "mobile_app_ipad_van_nico", "mobile_app_x"]
    assert _phones("") == [] and _phones(None) == []


async def test_work_goes_to_work_phones_only(make_hq):
    hq = make_hq([])
    hq.alerts.phones = [{"service": "mobile_app_nico"}, {"service": "mobile_app_other"}]
    hq.settings.work_phones = ["mobile_app_nico"]
    assert hq.alerts._phone_services(work=True) == ["mobile_app_nico"]
    assert hq.alerts._phone_services() == ["mobile_app_nico", "mobile_app_other"]
    hq.settings.work_phones = ["mobile_app_typo"]
    assert hq.alerts._phone_services(work=True) == []
    hq.settings.work_phones = []
    assert hq.alerts._phone_services(work=True) == ["mobile_app_nico", "mobile_app_other"]


async def test_what_counts_as_work(make_hq):
    hq = make_hq([])
    hq.settings.work_calendars = {"calendar.werk"}
    assert hq.is_work("mail")
    assert hq.is_work("butler", "Briefing met calendar.werk")
    assert not hq.is_work("butler", "Controleer de lampen")


async def test_notify_owner_in_a_work_run_reaches_work_phones_only(make_hq):
    hq = make_hq([
        response([tool_block("notify_owner", {"message": "afspraak"})], "tool_use"),
        response([text_block("klaar")], "end_turn"),
        response([tool_block("notify_owner", {"message": "lamp"})], "tool_use"),
        response([text_block("klaar")], "end_turn"),
    ])
    hq.settings.work_phones = ["mobile_app_nico"]
    hq.settings.work_calendars = {"calendar.werk"}
    hq.alerts.phones = [{"service": "mobile_app_nico"}, {"service": "mobile_app_other"}]
    sent = []

    async def call_service(domain, service, data=None, by_owner=False):
        sent.append(service)

    hq.ha.call_service = call_service
    agent = next(a.id for a in hq.org.agents if a.id != "mail")
    await hq.run_agent(agent, "Briefing uit calendar.werk", "routine")
    assert sent == ["mobile_app_nico"]
    sent.clear()
    await hq.run_agent(agent, "Controleer de lampen", "routine")
    assert sent == ["mobile_app_nico", "mobile_app_other"]
