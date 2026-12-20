"""The response contract. Ordered lists preserve column and step positions."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    @model_validator(mode="after")
    def no_blanks(self):
        for field, value in self:
            if value == "" or (isinstance(value, list) and any(
                isinstance(x, str) and not x.strip() for x in value
            )):
                raise ValueError(f"{field} cannot be blank")
        return self


class Attribute(Record):
    name: str
    data_type: str
    nullable: bool
    default_value: str | None
    description: str
    rationale: str


class Key(Record):
    name: str
    kind: Literal["PRIMARY", "ALTERNATE"]
    columns: list[str]
    rationale: str


class Entity(Record):
    name: str
    description: str
    rationale: str
    attributes: list[Attribute]
    keys: list[Key]


class Relationship(Record):
    name: str
    source: str
    target: str
    source_min: Literal[0, 1]
    source_max: Literal["1", "N"]
    target_min: Literal[0, 1]
    target_max: Literal["1", "N"]
    description: str
    rationale: str


Action = Literal["NO ACTION", "RESTRICT", "CASCADE", "SET NULL", "SET DEFAULT"]
Privilege = Literal["SELECT", "INSERT", "UPDATE", "DELETE"]


class ForeignKey(Record):
    name: str
    relationship: str
    child: str
    child_columns: list[str]
    parent: str
    parent_key: str
    on_delete: Action
    on_update: Action
    rationale: str


class RuleLink(Record):
    rule_code: str
    justification: str


class ColumnUse(Record):
    column: str
    role: Literal["KEY", "CONDITION", "DEPENDENCY"]


class Constraint(Record):
    name: str
    entity: str
    kind: Literal["CHECK", "UNIQUE", "EXCLUSION", "BUSINESS_RULE"]
    method: Literal["TABLE_CONSTRAINT", "PARTIAL_UNIQUE_INDEX", "TRIGGER", "APPLICATION"]
    condition: str | None
    description: str
    rationale: str
    attributes: list[ColumnUse]
    rules: list[RuleLink]


class IndexColumn(Record):
    column: str
    direction: Literal["ASC", "DESC"] | None


class Index(Record):
    name: str
    entity: str
    method: Literal["BTREE", "HASH", "GIN", "GIST", "BRIN", "SPGIST"]
    columns: list[IndexColumn]
    condition: str | None
    description: str
    rationale: str


class Step(Record):
    entity: str
    action: Privilege
    description: str


class Operation(Record):
    name: str
    description: str
    preconditions: str
    postconditions: str
    requires_transaction: bool
    rationale: str
    steps: list[Step]


class Permission(Record):
    entity: str
    privilege: Privilege
    justification: str


class Role(Record):
    name: str
    description: str
    rationale: str
    permissions: list[Permission]


class ReportField(Record):
    entity: str
    column: str
    role: Literal["INPUT", "OUTPUT", "FILTER", "GROUP_BY", "ORDER_BY", "JOIN"]


class Report(Record):
    name: str
    description: str
    calculation: str
    filter_condition: str | None
    grouping: str | None
    output_unit: str | None
    rationale: str
    attributes: list[ReportField]


class Design(Record):
    summary: str
    entities: list[Entity]
    relationships: list[Relationship]
    foreign_keys: list[ForeignKey]
    constraints: list[Constraint]
    indexes: list[Index]
    operations: list[Operation]
    roles: list[Role]
    reports: list[Report]
