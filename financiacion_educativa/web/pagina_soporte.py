"""Rasterización efímera de una página. No importar Django ni recibir credenciales."""
import math
import sys


def main():
    if sys.platform == 'linux':
        import resource
        limit = 512 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    import pypdfium2 as pdfium

    number = int(sys.argv[1])
    document = pdfium.PdfDocument(sys.stdin.buffer.read())
    if not 1 <= number <= len(document) <= 20:
        sys.exit(2)
    page = document[number - 1]
    width, height = page.get_size()
    if not all(math.isfinite(n) and n > 0 for n in (width, height)):
        sys.exit(2)
    # Una imagen, sin ejecutar acciones del PDF ni cargar recursos externos.
    scale = min(2.5, 2048 / max(width, height))
    bitmap = page.render(scale=scale, rev_byteorder=True)
    output = sys.stdout.buffer
    output.write(bytes([len(document)]))
    bitmap.to_pil().save(output, format='PNG')


if __name__ == '__main__':
    main()
