/** One PDF page per sheet page; the file is named `<project-slug>-<suffix>.pdf` (suffix in the UI language). */
export async function exportPdf(pages: HTMLElement[], title: string, suffix: string) {
  const [{ default: html2canvas }, { jsPDF }] = await Promise.all([import('html2canvas'), import('jspdf')]);
  await document.fonts.ready;
  const pdf = new jsPDF({ orientation: 'p', unit: 'mm', format: 'a4' });
  for (let index = 0; index < pages.length; index++) {
    const page = pages[index]; page.dataset.pdfPage = String(index);
    const shot = await html2canvas(page, { scale: 2.5, backgroundColor: '#ffffff', useCORS: true,
      onclone(document) {
        // The copy restarts the sheet's fade-in (opacity 0 → 1): without this the page is captured half
        // transparent and the PDF looks washed out.
        const still = document.createElement('style');
        still.textContent = '*,*::before,*::after{animation:none!important;transition:none!important}.a4{opacity:1!important;translate:none!important}';
        document.head.append(still);
        const sheet = document.querySelector<HTMLElement>('.sheet-pages');
        if (sheet) { sheet.style.transform = 'none'; sheet.style.zoom = '1'; sheet.style.width = '794px'; sheet.style.margin = '0'; }
        const wrap = document.querySelector<HTMLElement>('#sheetWrap');
        if (wrap) { wrap.style.position = 'absolute'; wrap.style.overflow = 'visible'; wrap.style.height = 'auto'; }
        const cloned = document.querySelector<HTMLElement>(`[data-pdf-page="${index}"]`);
        if (cloned) { cloned.style.transform = 'none'; cloned.style.boxShadow = 'none'; }
      },
    });
    if (index) pdf.addPage();
    pdf.addImage(shot.toDataURL('image/jpeg', 0.95), 'JPEG', 0, 0, 210, 297);
  }
  const slug = title.toLocaleLowerCase('tr-TR').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ı/g, 'i').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 70) || 'wirewise';
  const url = URL.createObjectURL(pdf.output('blob'));
  const link = document.createElement('a'); link.href = url; link.download = `${slug}-${suffix}.pdf`; document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
