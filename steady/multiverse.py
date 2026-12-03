"""Multiverse timeline: fork the edit into branches, compare them, merge the winning cuts."""
from dataclasses import dataclass, field


@dataclass
class Node:
    id: str
    name: str
    project: object
    parent: str | None = None
    note: str = ""
    merged_from: list = field(default_factory=list)
    pos: tuple = (0.0, 0.0)


class Multiverse:
    def __init__(self, project):
        project.branch = "main"
        self.nodes = {"b1": Node("b1", "main", project.clone())}
        self.current, self._n = "b1", 1

    def save(self, project):
        project.branch = self.nodes[self.current].name
        self.nodes[self.current].project = project.clone()

    def fork(self, project, name=None):
        self.save(project)
        self._n += 1
        nid = f"b{self._n}"
        name = name or f"branch {self._n}"
        p = project.clone()
        p.branch = name
        self.nodes[nid] = Node(nid, name, p, parent=self.current)
        self.current = nid
        return p

    def switch(self, project, nid):
        self.save(project)
        self.current = nid
        p = self.nodes[nid].project.clone()
        p.branch = self.nodes[nid].name
        return p

    def merge_range(self, project, src, t0, t1):
        """Take branch `src`'s cuts for timeline range [t0, t1) into the current timeline."""
        p = project.clone()
        p.splice(t0, t1, self.nodes[src].project.slice(t0, t1))
        self.nodes[self.current].merged_from.append(src)
        return p

    def merge_replace(self, project, src):
        p = self.nodes[src].project.clone()
        p.branch = self.nodes[self.current].name
        self.nodes[self.current].merged_from.append(src)
        return p

    def layout(self):
        """Tidy tree positions (x = depth, y = sibling order) for the node-graph widget."""
        kids = {}
        for n in self.nodes.values():
            kids.setdefault(n.parent, []).append(n.id)
        row = [0]

        def place(nid, depth):
            ch = kids.get(nid, [])
            if not ch:
                y = row[0]
                row[0] += 1
            else:
                ys = [place(c, depth + 1) for c in ch]
                y = sum(ys) / len(ys)
            self.nodes[nid].pos = (float(depth), float(y))
            return y
        place("b1", 0)
        return self.nodes
