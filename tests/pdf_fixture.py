"""Tiny deterministic, two-page searchable PDF for offline integration tests."""


def sample_pdf() -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 2 /Kids [4 0 R 6 0 R] >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for number, lines in enumerate((
        ("Results", "Reflective memory improved accuracy in repeated trials.",
         "The study compared a baseline with a memory-enabled agent."),
        ("Limitations", "The authors evaluated only English tasks.",
         "Results for other languages remain unknown."),
    )):
        stream = b"BT /F 14 Tf 36 470 Td 22 TL " + b" ".join(
            b"(" + line.encode("ascii") + b") Tj T*" for line in lines
        ) + b" ET"
        objects.extend((
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 530] "
            b"/Resources << /Font << /F 3 0 R >> >> /Contents %d 0 R >>" % (5 + number * 2),
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        ))
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(b"%d 0 obj\n" % index + obj + b"\nendobj\n")
    start = len(data)
    data.extend(b"xref\n0 8\n0000000000 65535 f \n")
    for offset in offsets:
        data.extend(b"%010d 00000 n \n" % offset)
    data.extend(b"trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start)
    return bytes(data)
