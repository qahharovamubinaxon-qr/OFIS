"""Registration-address use-cases: create/list, plus template import.

Each address's blank registration PDF is copied under
``templates/registration_<code>/`` so adding one never changes code — all
addresses share the one ``templates/registration/mapping.v1.json`` mapping.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from uuid import UUID

from src.common.errors import ValidationError
from src.common.logging import get_logger
from src.config import paths
from src.database.repositories.registration_address_repo import RegistrationAddressRepository
from src.domain.registration_address import RegistrationAddress

log = get_logger(__name__)


#: The parts of an address the program PRINTS onto the blank itself. When an
#: address has them, its template was made here and can be made again; when it
#: has none, a ready-made PDF was uploaded and what is printed on it is beyond
#: the program's reach.
_PRINTED_PARTS = ("oblast", "raion", "gorod", "ulitsa", "dom", "korpus",
                  "stroenie", "kvartira")

#: What may be changed on a saved address. ``internal_code`` is NOT here: it
#: names the folder the blank lives in, and renaming it would leave the file
#: behind while the record pointed at nothing.
EDITABLE = ("label", "address_text", "host_fio", "organization_name", "inn",
            "komnata", "regional_number", "notes",
            # хостелнинг «бошланиш санаси» қаерга тушиши — ҳар бланкада бошқача
            "stay_from_x", "stay_from_y", *_PRINTED_PARTS)


def can_reprint(address: RegistrationAddress) -> bool:
    """Can the program print this address's blank again?

    Yes when the address was typed into the table (the program printed the
    blank from it), no when a ready-made PDF was uploaded — then the address
    is part of the picture and only a new PDF can change it.
    """
    return any(getattr(address, part, None) for part in _PRINTED_PARTS)


class RegistrationAddressService:
    def __init__(self, repo: RegistrationAddressRepository) -> None:
        self._repo = repo

    def update(
        self,
        address_id: UUID,
        changes: dict,
        template_source: Path | None = None,
    ) -> RegistrationAddress:
        """Change a saved address — and re-print its blank to match.

        The street, the flat and the host are printed INTO the blank, so
        changing them in the list alone would leave the list saying one thing
        and the paper another. Whenever the program printed the blank, it
        prints it again from the new values.

        An address whose blank was uploaded ready-made cannot be re-printed:
        the fields are saved, the PDF is left as it is, and
        :func:`can_reprint` is how the caller knows to say so. A new PDF may
        be handed in as ``template_source`` to replace it.
        """
        address = self._repo.get(address_id)
        if address is None:
            raise ValidationError("Address not found",
                                  context={"id": str(address_id)})

        wanted = {k: v for k, v in changes.items() if k in EDITABLE}
        unknown = set(changes) - set(EDITABLE)
        if unknown:
            # Айниқса `internal_code`: уни ўзгартириш папкани ташлаб кетарди.
            log.warning("Манзилда ўзгартириб бўлмайдиган майдонлар: %s",
                        ", ".join(sorted(unknown)))
        updated = address.model_copy(update={**wanted, "updated_at": datetime.now()})

        if template_source is not None:
            updated = updated.model_copy(
                update={"template_path": self._import_template(updated, template_source)})
        elif can_reprint(updated) and self._ours_to_reprint(updated):
            updated = self._rebuild_template(updated)

        self._repo.upsert(updated)
        log.info("Манзил таҳрирланди: %s (бланка %s)", updated.label,
                 "қайта босилди" if template_source is not None
                 or can_reprint(updated) else "ўзгармади")
        return updated

    def list(self, kind: str | None = None) -> list[RegistrationAddress]:
        return self._repo.list_active(kind)

    def create_hostel(
        self,
        address: RegistrationAddress,
        template_source: Path | None = None,
    ) -> RegistrationAddress:
        """Register a hostel address (kind='hostel'). Its template is either an
        uploaded ready PDF or built from the bundled hostel blank with the
        address + host + organisation + ИНН printed on."""
        if self._repo.by_internal_code(address.internal_code):
            raise ValidationError(
                "Internal code already exists", context={"code": address.internal_code}
            )
        address = address.model_copy(update={"kind": "hostel"})
        if template_source is not None:
            from src.services.hostel_service import UPLOADED, write_stamp

            dest = self._hostel_dest(address)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(template_source, dest)
            # «Буни оператор тайёр ҳолда берган»: манзили расмнинг ўзида,
            # шунинг учун ОФИС унга фақат ишчи ва саналарни босади.
            write_stamp(dest, UPLOADED)
            address = address.model_copy(update={"template_path": dest})
        else:
            from src.services.hostel_service import HostelTemplateBuilder

            dest = self._hostel_dest(address)
            built = HostelTemplateBuilder().build(dest, address)
            address = address.model_copy(update={"template_path": built})
        if not address.template_path.exists():
            raise ValidationError(
                "Template file not found", context={"path": str(address.template_path)}
            )
        self._repo.upsert(address)
        log.info("Hostel address created: %s (%s)", address.label, address.internal_code)
        return address

    def create_mvdreg(
        self,
        address: RegistrationAddress,
        template_source: Path | None = None,
    ) -> RegistrationAddress:
        """Register an МВД РЕГИСТРАЦИЯ address (kind='mvdreg').

        Same road as a hostel's: a ready template PDF, or the office's own
        МВД blank with the address + host + organisation printed on. A
        taken internal code is quietly suffixed rather than refused — the
        office types a label, not codes — and the newest saved arrangement
        (печать/имзо spots, added texts, colours) is inherited so a second
        address starts where the first was left."""
        base = address.internal_code or "adres"
        code, attempt = base, 2
        while self._repo.by_internal_code(code):
            code = f"{base}-{attempt}"
            attempt += 1
        address = address.model_copy(update={"kind": "mvdreg",
                                             "internal_code": code})
        dest = self._mvdreg_dest(address)
        from src.services import mvdreg_service

        mvdreg_service.seed_layout(dest)
        if template_source is not None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(template_source, dest)
            address = address.model_copy(update={"template_path": dest})
        else:
            built = mvdreg_service.MvdRegTemplateBuilder().build(dest, address)
            address = address.model_copy(update={"template_path": built})
        if not address.template_path.exists():
            raise ValidationError(
                "Template file not found", context={"path": str(address.template_path)}
            )
        self._repo.upsert(address)
        log.info("MvdReg address created: %s (%s)", address.label,
                 address.internal_code)
        return address

    @staticmethod
    def _mvdreg_dest(address: RegistrationAddress) -> Path:
        return (paths.user_templates_dir()
                / f"mvdreg_{address.internal_code.lower()}" / "template.pdf")

    def set_stay_from(self, address_id: UUID,
                      spot: tuple[float, float] | None) -> RegistrationAddress:
        """Remember where this hostel wants the stay-start date printed.

        ``None`` puts it back where the form itself puts it.
        """
        address = self._repo.get(address_id)
        if address is None:
            raise ValidationError("Хостел топилмади", context={"id": str(address_id)})
        x, y = spot if spot is not None else (None, None)
        address = address.model_copy(update={"stay_from_x": x, "stay_from_y": y})
        self._repo.upsert(address)
        log.info("Stay-from spot for %s: %s", address.label, spot or "default")
        return address

    @staticmethod
    def _hostel_dest(address: RegistrationAddress) -> Path:
        return (paths.user_templates_dir()
                / f"hostel_{address.internal_code.lower()}" / "template.pdf")

    def get(self, address_id: UUID) -> RegistrationAddress | None:
        return self._repo.get(address_id)

    def count(self) -> int:
        return self._repo.count()

    def archive(self, address_id: UUID) -> None:
        """Remove from the picker (soft delete — nothing on disk is lost)."""
        self._repo.archive(address_id)
        log.info("Registration address archived: %s", address_id)

    def list_archived(self, kind: str | None = None) -> list[RegistrationAddress]:
        """Addresses removed from the picker — still fully recoverable."""
        return self._repo.list_archived(kind)

    def restore(self, address_id: UUID) -> RegistrationAddress:
        """Bring a removed address back.

        If its template file is gone (an address created before templates moved
        to AppData — an EXE rebuild wiped the program folder), the blank is
        re-printed from the address data that the database still holds.
        """
        address = self._repo.get(address_id)
        if address is None:
            raise ValidationError("Address not found", context={"id": str(address_id)})
        self._repo.restore(address_id)
        if not address.template_path.exists():
            address = self._rebuild_template(address)
            self._repo.upsert(address)
        log.info("Registration address restored: %s", address.label)
        return address

    def reprints_blank(self, address: RegistrationAddress) -> bool:
        """Бу манзилни сақлаганда бланка қайта босиладими?

        Оператор нимани кутишини билиши керак: тайёр юкланган бланкада
        манзил расмнинг ичида туради ва ўзгармайди.
        """
        return can_reprint(address) and self._ours_to_reprint(address)

    def _ours_to_reprint(self, address: RegistrationAddress) -> bool:
        """Is this blank one OFIS printed, or one the operator handed in?

        Only our own is ever printed again. A hostel blank the operator
        uploaded already carries its address in the picture: printing over
        it would put a second address on a filed form.
        """
        from src.services.hostel_service import (UPLOADED, printed_by_ofis,
                                                 read_stamp)

        stamp = read_stamp(address.template_path)
        if stamp == UPLOADED:
            return False
        if stamp is not None or address.kind != "hostel":
            return True
        # Белгисиз эски хостел бланкаси: расмнинг ўзи айтиб беради —
        # бириктирилган бўш бланка матнсиз, шунинг учун ундаги ҳар қандай
        # матн ОФИС босгани.
        return printed_by_ofis(address.template_path)

    def reprint_outdated(
        self, addresses: list[RegistrationAddress]
    ) -> list[RegistrationAddress]:
        """Print again the hostel blanks an older OFIS printed crooked.

        Until the blank's cells were measured, район, шаҳар ва комната landed
        below their boxes. The fix is in the map, so every blank OFIS printed
        itself is re-printed once, here, instead of the operator having to
        re-save each hostel by hand. A blank handed in ready is never touched.
        """
        from src.services.hostel_service import (UPLOADED, needs_reprint,
                                                 printed_by_ofis, read_stamp,
                                                 write_stamp)

        out: list[RegistrationAddress] = []
        for address in addresses:
            if address.kind != "hostel":
                out.append(address)
                continue
            # Белгисиз бланкани расмидан таниб, бир марта белгилаб қўямиз:
            # кейинги сафар уни очиб ўтиришнинг кераги қолмайди.
            if (read_stamp(address.template_path) is None
                    and not printed_by_ofis(address.template_path)):
                write_stamp(address.template_path, UPLOADED)
                out.append(address)
                continue
            if not (can_reprint(address) and self._ours_to_reprint(address)
                    and needs_reprint(address.template_path)):
                out.append(address)
                continue
            try:
                fixed = self._rebuild_template(address)
            except (OSError, RuntimeError, ValueError, ValidationError) as exc:
                log.warning("Хостел бланкасини қайта босиб бўлмади: %s (%s)",
                            address.label, exc)
                out.append(address)
                continue
            self._repo.upsert(fixed)
            log.info("Хостел бланкаси тузатилди (манзил катакка тушмаган эди): %s",
                     address.label)
            out.append(fixed)
        return out

    def _rebuild_template(self, address: RegistrationAddress) -> RegistrationAddress:
        """Re-print the blank for an address whose template file went missing."""
        if address.kind == "hostel":
            from src.services.hostel_service import HostelTemplateBuilder

            built = HostelTemplateBuilder().build(self._hostel_dest(address), address)
        else:
            from src.services.address_template_builder import AddressTemplateBuilder

            dest_dir = (paths.user_templates_dir()
                        / f"registration_{address.internal_code.lower()}")
            dest_dir.mkdir(parents=True, exist_ok=True)
            built = AddressTemplateBuilder().build(
                dest_dir / "template.pdf",
                oblast=address.oblast, raion=address.raion, gorod=address.gorod,
                ulitsa=address.ulitsa, dom=address.dom, korpus=address.korpus,
                stroenie=address.stroenie, kvartira=address.kvartira,
                host_fio=address.host_fio, regional_number=address.regional_number,
            )
        log.info("Template rebuilt for %s → %s", address.label, built)
        return address.model_copy(update={"template_path": built})

    def create(
        self,
        address: RegistrationAddress,
        template_source: Path | None = None,
        *,
        build_from_blank: bool = False,
    ) -> RegistrationAddress:
        """Register an address. Its template comes from either an uploaded
        ready-made PDF (``template_source``) or, when ``build_from_blank`` is
        set, is generated from the blank with the address data printed in."""
        if self._repo.by_internal_code(address.internal_code):
            raise ValidationError(
                "Internal code already exists", context={"code": address.internal_code}
            )
        if template_source is not None:
            address = address.model_copy(
                update={"template_path": self._import_template(address, template_source)}
            )
        elif build_from_blank:
            from src.services.address_template_builder import AddressTemplateBuilder

            dest_dir = paths.user_templates_dir() / f"registration_{address.internal_code.lower()}"
            dest_dir.mkdir(parents=True, exist_ok=True)
            built = AddressTemplateBuilder().build(
                dest_dir / "template.pdf",
                oblast=address.oblast, raion=address.raion, gorod=address.gorod,
                ulitsa=address.ulitsa, dom=address.dom, korpus=address.korpus,
                stroenie=address.stroenie, kvartira=address.kvartira,
                host_fio=address.host_fio, regional_number=address.regional_number,
            )
            address = address.model_copy(update={"template_path": built})
        if not address.template_path.exists():
            raise ValidationError(
                "Template file not found", context={"path": str(address.template_path)}
            )
        self._repo.upsert(address)
        log.info("Registration address created: %s (%s)", address.label, address.internal_code)
        return address

    def _import_template(self, address: RegistrationAddress, source: Path) -> Path:
        """Take in a ready-made blank. A hostel's lives in its own folder —
        putting it under ``registration_*`` would leave the hostel pointing
        at a file its own section never looks for."""
        if address.kind == "hostel":
            dest = self._hostel_dest(address)
        else:
            dest_dir = (paths.user_templates_dir()
                        / f"registration_{address.internal_code.lower()}")
            dest = dest_dir / "template.pdf"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest)
        from src.services.hostel_service import UPLOADED, write_stamp

        # Белги ҳар бўлимда қолдирилади: кейинроқ ҳеч ким бу бланканинг
        # устига иккинчи манзил босмаслиги учун.
        write_stamp(dest, UPLOADED)
        return dest
