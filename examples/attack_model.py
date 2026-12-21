from __future__ import annotations

from datetime import datetime

from security_vision_alchemy import (
    BoolProperty,
    Entity,
    EntityLinkProperty,
    Reference,
    ReferenceProperty,
    StringProperty,
    SystemProperty,
)

ORGANIZATIONS = Reference(
    schema="dbo",
    table="Organizations",
    columns={"name": "Name"},
    label="name",
)

STATUS_REFERENCE = Reference(
    schema="ref",
    table="R_431",
    columns={"phase": "C_2308"},
    label="phase",
)

PRIORITY_REFERENCE = Reference(
    schema="ref",
    table="R_421",
    columns={"name": "C_2222"},
    label="name",
)

SPURIOUS_REFERENCE = Reference(
    schema="ref",
    table="R_424",
    columns={"name": "C_2238"},
    label="name",
)

EMPLOYEES = Reference(
    schema="dbo",
    table="Employees",
    columns={"fullname": "FullName", "email": "Email"},
    label="fullname",
)


class Attack(Entity):
    """Example SecurityVision attack model used in README and tests."""

    __type_id__ = 64

    id = SystemProperty(1)
    type_id = SystemProperty(2)
    registration_time = SystemProperty(4)

    title = StringProperty(3)
    customer = ReferenceProperty(6, reference=ORGANIZATIONS)
    branch = ReferenceProperty(1632, reference=ORGANIZATIONS)
    responsible = ReferenceProperty(622, reference=EMPLOYEES)
    status = ReferenceProperty(1419, reference=STATUS_REFERENCE)
    priority = ReferenceProperty(1300, reference=PRIORITY_REFERENCE)
    spurious = ReferenceProperty(1401, reference=SPURIOUS_REFERENCE)

    incident_data_source = ReferenceProperty(893)
    parent_attack = EntityLinkProperty(1646)

    rule_name = StringProperty(1291)
    initiator_username = StringProperty(1329, many=True)
    sla_violated = BoolProperty(1832)


def build_example_query():
    return (
        Attack.select(
            Attack.id,
            Attack.title,
            Attack.customer,
            Attack.registration_time,
            Attack.branch.as_label("branch_name"),
            Attack.status.phase.label("status_phase"),
            # {"id": ..., "name": ...} одним JSON-полем
            Attack.priority.as_json("priority"),
            Attack.responsible.as_json("responsible")
        )
        .where(Attack.registration_time >= datetime.fromisoformat("2026-01-01T00:00:00+03:00"))
        .where(Attack.parent_attack.has_no_value())
        .where(Attack.branch != 1)
        .where(Attack.incident_data_source.not_in([79, 129]))
        .where(Attack.rule_name.not_like("WEBCARTA"))
        .where(
            Attack.rule_name.not_in(
                [
                    "Custom_000_Incident_Control_Forward_SIEM_To_IRP",
                    "CARTA_Incident_Control_Forward_SIEM_To_IRP",
                    "Custom_Control_KUMA_to_SOC_IRP",
                    "Custom_Incident_Control_Forward_KUMA_To_IRP",
                    "CARTA_Monitoring_Incidents",
                ]
            )
        )
        .where(Attack.status.phase.not_in(("В ожидании",)))
        .order_by(Attack.registration_time.desc())
        .limit(100)
    )


if __name__ == "__main__":
    print(build_example_query().to_sql(literal_binds=True))
