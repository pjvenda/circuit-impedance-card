"""Does what the page does, through the same commands."""

from custom_components.circuit_impedance.const import DOMAIN
from custom_components.circuit_impedance.forms import shown_values
from custom_components.circuit_impedance.installation import read
from custom_components.circuit_impedance.saving import version_of


class Page:
    def __init__(self, hass, connect, entry):
        self.hass, self.entry = hass, entry
        self._connect, self._client = connect, None
        self.announced = None

    async def client(self):
        """Connects when first used, because tests that move the clock end a waiting connection."""
        if self._client is None:
            self._client = await self._connect(self.hass)
        return self._client

    async def load(self):
        client = await self.client()
        await client.send_json_auto_id({"type": f"{DOMAIN}/edit"})
        assert (await client.receive_json())["success"]
        return (await client.receive_json())["event"]

    async def call(self, command, **fields):
        """The answer, whether or not a change is announced first."""
        client = await self.client()
        await client.send_json_auto_id(
            {"type": f"{DOMAIN}/{command}", "entry": self.entry.entry_id, **fields}
        )
        self.announced = None
        while (message := await client.receive_json())["type"] == "event":
            self.announced = message["event"]
        await self.hass.async_block_till_done()  # Saving can reload the estimates
        return message["result"] if message["success"] else message["error"]

    async def change(self, action, version=None, **fields):
        return await self.call(
            "change", version=version or version_of(self.entry), action=action, **fields
        )

    async def edit(self, item, sensors=None, answers=None, **changes):
        """Changes some fields of the form of an item."""
        form = shown_values(self.home.item(item)) | changes
        form["sensors"] = form.get("sensors", {}) | (sensors or {})
        return await self.change("put", item=item, form=form, **(answers or {}))

    async def read_text(self, text, version=None, **fields):
        return await self.call(
            "import", version=version or version_of(self.entry), text=text, **fields
        )

    async def import_text(self, text, **fields):
        """Uses the sensors that exist here, reads the review and saves."""
        answer = await self.read_text(text, **fields)
        if "sensors" in answer:
            fields["sensors"] = matched(answer["sensors"])
            answer = await self.read_text(text, **fields)
        saved = await self.read_text(text, **fields, save=answer["review"]["clears"])
        assert saved == {"saved": True}
        return answer["review"]

    @property
    def home(self):
        return read(self.entry.options["installation"])


def matched(sensors, **uses):
    """What the page sends back: the same sensor if it exists here, unless told otherwise."""
    return [
        {"field": s["field"], "entity": s["entity"], **({"use": use} if use else {})}
        for s in sensors
        for use in [uses.get(s["entity"].partition(".")[2], s["entity"] if s["exists"] else None)]
    ]
