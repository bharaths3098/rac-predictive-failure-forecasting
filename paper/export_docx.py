"""Word version of the manuscript: flatten main.tex (inline the \\input files, resolve cross-references from main.aux) and convert with pandoc.

    python paper/export_docx.py OUTPUT.docx
"""
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

P = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve()
s = (P / "main.tex").read_text()


def inline(text):
    def rep(m):
        name = m.group(1)
        f = P / (name if name.endswith(".tex") else name + ".tex")
        return inline(f.read_text()) if f.exists() else m.group(0)
    return re.sub(r"\\input\{([^}]+)\}", rep, text)


s = inline(s)


def strip_resizebox(text):
    key = "\\resizebox{\\textwidth}{!}{"
    while key in text:
        i = text.index(key)
        j, depth = i + len(key), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        text = text[:i] + text[i + len(key):j - 1] + text[j:]
    return text


s = strip_resizebox(s)
aux = (P / "main.aux").read_text()
labels = dict(re.findall(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}", aux))
s = re.sub(r"\\ref\{([^}]+)\}", lambda m: labels.get(m.group(1), "?"), s)
s = re.sub(r"\\label\{[^}]+\}", "", s)
s = s.replace("\\caption*", "\\caption").replace("\\linenumbers", "").replace("\\doublespacing", "")
s = s.replace("$U(-1/\\sqrt{n_{in}},1/\\sqrt{n_{in}})$", "U(\u22121/\u221an_in, 1/\u221an_in)")
tmp = Path(tempfile.mkdtemp())
(tmp / "flat.tex").write_text(s)
shutil.copytree(P / "figures", tmp / "figures")
shutil.copy(P / "references.bib", tmp / "references.bib")
subprocess.run(["pandoc", "flat.tex", "-f", "latex+raw_tex", "-t", "docx", "--citeproc", "--bibliography=references.bib", "--resource-path=.:figures", "-o", str(out)], cwd=tmp, check=True)
txt = subprocess.run(["pandoc", str(out), "-t", "plain"], capture_output=True, text=True).stdout
print("written", out, out.stat().st_size, "bytes;", "unresolved references:", txt.count("?"), "; 'Table ?':", txt.count("Table ?"))
