from dataclasses import dataclass
import re


@dataclass
class LogicCondition:
    # Keep the chain interface compatible with switch-state entries.
    # An empty key name cannot collide with any exported INI variable.
    expression: str
    key_name: str = ""
    tmp_value: int = 0


def condition_string(keys):
    # Parenthesized gate expressions preserve OR precedence inside a chain.
    # Ordinary switch entries retain their existing output format.
    return " && ".join(
        key.expression if isinstance(key, LogicCondition)
        else f"{key.key_name} == {key.tmp_value}"
        for key in keys
    )


def gate_condition(operation, alias_a, state_a, alias_b, state_b, counts):
    # Resolve explicit aliases only; automatic variable numbers are unstable.
    # Reject missing variables and invalid states before generating an INI.
    def operand(alias, state):
        alias = str(alias or "").strip()
        if re.fullmatch(r"[A-Za-z0-9]+", alias) is None:
            raise ValueError("逻辑门需要切换键的变量别名: " + alias)
        name = "$" + alias
        if name not in counts:
            raise ValueError("逻辑门找不到切换键变量别名，请在按键切换节点设置相同别名: " + alias)
        if not 0 <= state < counts[name]:
            # Report the actual domain, especially for a one-state switch.
            raise ValueError(
                f"逻辑门状态超出切换键范围: {alias}，请求 {state}，有效状态 0–{counts[name] - 1}"
            )
        return f"{name} == {state}", name

    a, name_a = operand(alias_a, state_a)
    if operation == "NOT":
        return LogicCondition(f"!({a})"), {name_a}
    b, name_b = operand(alias_b, state_b)
    # XOR is expressed with comparisons supported by the existing INI syntax.
    # This avoids depending on a separate bitwise XOR operator.
    expressions = {
        "AND": f"({a} && {b})",
        "OR": f"({a} || {b})",
        "XOR": f"(({a}) != ({b}))",
        "NAND": f"!({a} && {b})",
        "NOR": f"!({a} || {b})",
        "XNOR": f"(({a}) == ({b}))",
    }
    if operation not in expressions:
        raise ValueError("未知逻辑门: " + str(operation))
    return LogicCondition(expressions[operation]), {name_a, name_b}
