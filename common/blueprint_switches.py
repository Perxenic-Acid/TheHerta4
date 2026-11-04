"""Blueprint-wide alias declarations, independent of mesh/output reachability."""
import hashlib
import math
import re
from dataclasses import dataclass

from .m_key import M_Key


@dataclass
class BlueprintSwitches:
    namespace: str
    keys: dict

    @classmethod
    def collect(cls, tree, workspace_name="", output_node=None):
        # Visit reusable groups once; their explicit aliases are shared too.
        # Muted nodes do not define runtime controls or enlarge state periods.
        keys = {}
        counts = {}
        visited = set()

        def visit(current):
            if current is None or id(current) in visited:
                return
            visited.add(id(current))
            for node in getattr(current, "nodes", []):
                if getattr(node, "mute", False):
                    continue
                kind = getattr(node, "bl_idname", "")
                if kind == "SSMTNode_SwitchKey":
                    alias = str(getattr(node, "key_alias", "") or "").strip()
                    count = len(getattr(node, "inputs", []))
                    if not alias:
                        continue
                    if re.fullmatch(r"[A-Za-z0-9]+", alias) is None:
                        raise ValueError("按键切换节点的变量别名只能包含英文字母和数字: " + alias)
                    if count == 0:
                        raise ValueError("别名切换键至少需要一个状态: " + alias)
                    name = "$" + alias
                    shortcut = str(getattr(node, "key_name", "") or "").strip()
                    if name in keys:
                        previous = keys[name].initialize_vk_str
                        if previous and shortcut and previous.casefold() != shortcut.casefold():
                            raise ValueError("同别名切换键设置了不同快捷键: " + alias)
                        if shortcut:
                            keys[name].initialize_vk_str = shortcut
                    else:
                        keys[name] = M_Key(key_name=name, initialize_vk_str=shortcut,
                                           comment=getattr(node, "comment", ""))
                    counts[name] = math.lcm(counts.get(name, 1), count)
                elif kind == "SSMTBlueprintGroupNode":
                    visit(getattr(node, "node_tree", None))

        visit(tree)
        if output_node is not None:
            # Reachability selects controls, while discovery still resolves free aliases.
            # Include parents belong to the same export; unused legacy nodes do not.
            used = set()
            walked = set()

            def use(node):
                if id(node) in walked or getattr(node, "mute", False):
                    return
                walked.add(id(node))
                kind = getattr(node, "bl_idname", "")
                if kind == "SSMTNode_SwitchKey":
                    alias = str(getattr(node, "key_alias", "") or "").strip()
                    if alias:
                        used.add("$" + alias)
                if kind == "SSMTNode_LogicGate":
                    used.add("$" + str(getattr(node, "alias_a", "") or "").strip())
                    if getattr(node, "operation", "") != "NOT":
                        used.add("$" + str(getattr(node, "alias_b", "") or "").strip())
                if kind == "SSMTBlueprintGroupNode":
                    for inner in getattr(getattr(node, "node_tree", None), "nodes", []):
                        if getattr(inner, "bl_idname", "") == "NodeGroupOutput":
                            use(inner)
                for socket in getattr(node, "inputs", []):
                    for link in getattr(socket, "links", []):
                        use(link.from_node)

            use(output_node)
            keys = {name: key for name, key in keys.items() if name in used}
        for name, count in counts.items():
            if name not in keys:
                continue
            keys[name].value_list = list(range(count))
        # Namespace identity is stable across exports and distinct across blueprints.
        identity = workspace_name + "\0" + str(getattr(tree, "name", ""))
        namespace = "ssmt_switches_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
        return cls(namespace, keys)

    @property
    def counts(self):
        return {name: len(key.value_list) for name, key in self.keys.items()}

    def reference(self, name):
        return "$\\" + self.namespace + "\\" + ("switch_" if name in self.keys else "") + name.lstrip("$")

    def qualify_ini(self, body):
        # Rewrite complete variable tokens only, never prefixes or qualified names.
        # Comments and file/resource assignments must remain byte-for-byte intact.
        def variable(match):
            name = match.group(0)
            return self.reference(name) if name in self.keys else name

        lines = []
        local_gui = re.search(r"^\s*global\s+\$ActiveCharacter\b", body, re.I | re.M)
        for line in body.splitlines():
            code, separator, comment = line.partition(";")
            if not re.match(r"\s*(?:filename|namespace|include)\s*=", code, re.I):
                code = re.sub(r"(?<![\w\\])\$[A-Za-z0-9_]+(?![\w\\])", variable, code)
            # An alias-only output has no local GUI declaration to activate.
            # Redirect that assignment instead of leaving an undeclared local flag.
            if not local_gui and re.fullmatch(r"\s*\$ActiveCharacter\s*=\s*1\s*", code, re.I):
                code = re.sub(r"\$ActiveCharacter", lambda _: "$\\" + self.namespace + "\\ActiveCharacter", code, flags=re.I)
            lines.append(code + (separator + comment if separator else ""))
            # Existing draw detection activates the shared controls as well.
            # Keep local activation variables for anonymous/local switch controls.
            activation = re.fullmatch(r"(\s*)\$(active\d+|ActiveCharacter)\s*=\s*1\s*", line, re.I)
            if activation and (local_gui or activation[2].lower() != "activecharacter"):
                target = "$active0" if activation[2].lower().startswith("active") and activation[2].lower() != "activecharacter" else "$ActiveCharacter"
                lines.append(activation[1] + "$\\" + self.namespace + "\\" + target[1:] + " = 1")
        return "\n".join(lines) + "\n"
