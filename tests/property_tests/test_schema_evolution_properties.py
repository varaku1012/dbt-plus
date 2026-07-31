"""
Property-Based Tests for Schema Evolution

**Feature: dbt-adls-snowflake-loader, Property 9: Schema evolution with allow flag**
**Validates: Requirements 5.5, 5.6**
"""

import pytest
from hypothesis import given, settings, strategies as st


class SchemaDriftError(Exception):
    """Raised when schema drift is not allowed."""


def apply_schema_evolution_decision(current_cols, incoming_cols, allow_schema_evolution):
    """
    Mirror the handle_schema_evolution macro logic in pure Python:
    - Additive changes allowed only when allow_schema_evolution is True.
    - Type changes are always treated as breaking changes.
    Returns list of new columns when allowed; otherwise raises SchemaDriftError.
    """
    new_cols = []
    for col, incoming_type in incoming_cols.items():
        if col not in current_cols:
            new_cols.append(col)
        elif current_cols[col] != incoming_type:
            raise SchemaDriftError(f"Type change for {col}: {current_cols[col]} -> {incoming_type}")

    if not allow_schema_evolution and new_cols:
        raise SchemaDriftError(f"Schema drift not allowed; new columns: {new_cols}")

    return new_cols


name_strategy = st.text(
    alphabet=st.characters(whitelist_categories=("Lu", "Ll", "Nd"), whitelist_characters="_"),
    min_size=1,
    max_size=8,
)
type_strategy = st.sampled_from(["VARCHAR", "NUMBER", "BOOLEAN", "TIMESTAMP_NTZ"])


@st.composite
def base_and_superset(draw):
    base = draw(st.dictionaries(name_strategy, type_strategy, min_size=1, max_size=5))
    extra_names = draw(st.lists(name_strategy, min_size=1, max_size=3, unique=True))
    extra_names = [n for n in extra_names if n not in base]
    if not extra_names:
        extra_names = [f"NEW_{len(base)}"]
    extra_types = draw(st.lists(type_strategy, min_size=len(extra_names), max_size=len(extra_names)))
    incoming = dict(base)
    for name, typ in zip(extra_names, extra_types):
        incoming[name] = typ
    return base, incoming, extra_names


@st.composite
def base_with_type_change(draw):
    base = draw(st.dictionaries(name_strategy, type_strategy, min_size=1, max_size=5))
    change_col = draw(st.sampled_from(list(base.keys())))
    new_type = draw(type_strategy.filter(lambda t: t != base[change_col]))
    incoming = dict(base)
    incoming[change_col] = new_type
    return base, incoming, change_col


@given(data=base_and_superset())
@settings(max_examples=75, deadline=None)
def test_property_9_additive_allowed(data):
    """
    When allow_schema_evolution=True and incoming schema is a strict superset
    with identical types on existing columns, new columns are returned.
    """
    current, incoming, extras = data
    new_cols = apply_schema_evolution_decision(current, incoming, allow_schema_evolution=True)
    assert set(new_cols) == set(extras)


@given(data=base_and_superset())
@settings(max_examples=75, deadline=None)
def test_property_9_additive_rejected_when_disallowed(data):
    """
    When allow_schema_evolution=False and incoming schema adds columns,
    a SchemaDriftError is raised.
    """
    current, incoming, _ = data
    with pytest.raises(SchemaDriftError):
        apply_schema_evolution_decision(current, incoming, allow_schema_evolution=False)


@given(data=base_with_type_change())
@settings(max_examples=50, deadline=None)
def test_property_9_type_change_rejected(data):
    """
    Type changes are treated as breaking changes regardless of the allow flag.
    """
    current, incoming, _ = data
    with pytest.raises(SchemaDriftError):
        apply_schema_evolution_decision(current, incoming, allow_schema_evolution=True)

