"""Prepare a data-free submission ZIP from an explicit allowlist; no Git/network actions."""
import hashlib
import json
from pathlib import Path
import re
import textwrap
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def design_pdf():
    """Simple printable two-page companion, using PDF's built-in Helvetica font."""
    lines = []
    for line in (ROOT/'DESIGN.md').read_text().splitlines():
        plain = line.replace('`','').lstrip('#').strip().replace('—','-')
        lines.extend(textwrap.wrap(plain,width=96) or [''])
    pages = [lines[i:i+57] for i in range(0,len(lines),57)]
    if len(pages) > 2:
        raise ValueError('Design exceeds two printable pages; shorten DESIGN.md.')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    kids = []
    for page in pages:
        page_id = len(objects)+1
        kids.append(f'{page_id} 0 R')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {page_id+1} 0 R >>'.encode())
        commands = ['BT /F1 9.5 Tf 12.8 TL 42 800 Td']
        for i,line in enumerate(page):
            text = line.encode('ascii','replace').decode().replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
            commands.append(('T* ' if i else '')+f'({text}) Tj')
        commands.append('ET')
        stream = '\n'.join(commands).encode()
        objects.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream')
    objects[1] = f'<< /Type /Pages /Kids [{" ".join(kids)}] /Count {len(pages)} >>'.encode()
    data = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for n,obj in enumerate(objects,1):
        offsets.append(len(data))
        data.extend(f'{n} 0 obj\n'.encode()+obj+b'\nendobj\n')
    start = len(data)
    data.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        data.extend(f'{offset:010} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    (ROOT/'DESIGN.pdf').write_bytes(data)
    return len(pages)


def main():
    pages = design_pdf()
    names = '''README.md DESIGN.md DESIGN.pdf LICENSE NOTICE THIRD_PARTY_NOTICES.md AGENTS.md .env.example .gitignore
        pyproject.toml uv.lock submission.json schema.sql eval_summary.json
        agent.py agent_tools.py answer_validation.py business_rules.py check_contract.py contract.py
        data_access.py evidence_dates.py llm_client.py run_agent.py run_sql.py runtime_limits.py
        semantic_layer.py sql_safety.py sql_tool.py
        docs/business_rules.md docs/semantic_layer_design.md
        evaluation/__init__.py evaluation/run_eval.py evaluation/cases.json evaluation/oracles.sql
        evaluation/expected_answers.json evaluation/historical_observations.json evaluation/README.md
        evaluation/results/historical_report.json evaluation/results/offline_tests.txt
        evaluation/results/offline_contract.txt tools/package_submission.py
        evaluation/previous/historical_observations.json evaluation/previous/historical_report.json
        evaluation/previous/eval_summary.json evaluation/results/cloudflare_rerun_review.json
        evaluation/results/cloudflare_rerun_replay/replay_report.json
        evaluation/results/cloudflare_rerun_replay/eval_summary.json'''.split()
    names += [str(p.relative_to(ROOT)) for p in sorted((ROOT/'tests').glob('*.py'))]
    names += ['tests/oracles.sql']
    patterns = [re.compile(rb'gsk_[A-Za-z0-9]{20,}'),re.compile(rb'sk-(?:proj-)?[A-Za-z0-9_-]{20,}'),
                re.compile(rb'AKIA[A-Z0-9]{16}'),re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')]
    manifest = {}
    for name in names:
        path = ROOT/name
        if not path.is_file():
            raise ValueError(f'Required submission file missing: {name}')
        content = path.read_bytes()
        if any(pattern.search(content) for pattern in patterns):
            raise ValueError(f'Possible credential in allowlisted file: {name}; value withheld.')
        manifest[name] = hashlib.sha256(content).hexdigest()
    target = ROOT/'dist'
    target.mkdir(exist_ok=True)
    (target/'manifest.json').write_text(json.dumps({'design_pages':pages,'sha256':manifest},indent=2)+'\n')
    archive = target/'intelliclaim-submission.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name in names:
            info = zipfile.ZipInfo('intelliclaim/'+name,date_time=(2026,1,1,0,0,0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info,(ROOT/name).read_bytes())
        info = zipfile.ZipInfo('intelliclaim/SUBMISSION_MANIFEST.json',date_time=(2026,1,1,0,0,0))
        info.external_attr = 0o644 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info,(target/'manifest.json').read_bytes())
    (target/'SHA256SUMS.txt').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n')
    print(f'Prepared {archive.relative_to(ROOT)}: {len(names)} files, design {pages} pages; no data/private configs/internal logs.')


if __name__ == '__main__':
    main()
