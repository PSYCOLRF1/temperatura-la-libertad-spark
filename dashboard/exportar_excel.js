"use strict";

const xmlDeclaration = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
const sheetNamespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
const officeRelationships = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const packageRelationships = "http://schemas.openxmlformats.org/package/2006/relationships";
const escapeXml = value => String(value).replace(/[&<>"']/g, c =>
  ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&apos;"})[c]);
const sheetType = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml";
const stringCell = (col, row, value, style=0) =>
  `<c r="${col}${row}" s="${style}" t="inlineStr"><is><t>${escapeXml(value)}</t></is></c>`;
const numberCell = (col, row, value, style=0) =>
  `<c r="${col}${row}" s="${style}"><v>${Number(value.toPrecision(15))}</v></c>`;

function sheetColumns(widths) {
  return "<cols>" + widths.map((width, i) =>
    `<col min="${i + 1}" max="${i + 1}" width="${width}" customWidth="1"/>`).join("") + "</cols>";
}

function storedZip(files) {
  const encoder = new TextEncoder(), chunks = [], directory = [];
  const header = size => {
    const bytes = new Uint8Array(size), view = new DataView(bytes.buffer);
    return {bytes, u16: (i, v) => view.setUint16(i, v, true), u32: (i, v) => view.setUint32(i, v, true)};
  };
  const crc32 = bytes => {
    let crc = -1;
    for (const byte of bytes) {
      crc ^= byte;
      for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
    }
    return (crc ^ -1) >>> 0;
  };
  let offset = 0, directoryLength = 0;
  for (const [name, content] of Object.entries(files)) {
    const path = encoder.encode(name), payload = encoder.encode(xmlDeclaration + content);
    const crc = crc32(payload), size = payload.length, date = ((2026 - 1980) << 9) | 33;
    const local = header(30), central = header(46);
    local.u32(0, 0x04034b50); local.u16(4, 20); local.u16(6, 0x800); local.u16(12, date);
    local.u32(14, crc); local.u32(18, size); local.u32(22, size); local.u16(26, path.length);
    central.u32(0, 0x02014b50); central.u16(4, 20); central.u16(6, 20); central.u16(8, 0x800);
    central.u16(14, date); central.u32(16, crc); central.u32(20, size); central.u32(24, size);
    central.u16(28, path.length); central.u32(42, offset);
    chunks.push(local.bytes, path, payload);
    directory.push(central.bytes, path);
    offset += local.bytes.length + path.length + size;
    directoryLength += central.bytes.length + path.length;
  }
  const entries = Object.keys(files).length, end = header(22);
  end.u32(0, 0x06054b50); end.u16(8, entries); end.u16(10, entries);
  end.u32(12, directoryLength); end.u32(16, offset);
  return new Blob([...chunks, ...directory, end.bytes],
    {type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
}

function summarySheet(rows, site, model, period, averageError) {
  const readableDate = iso => iso.split("-").reverse().join("/");
  const coverage = `${readableDate(rows[0][0])} al ${readableDate(rows.at(-1)[0])}`;
  const entries = [
    ["Lugar seleccionado", site],
    ["Periodo seleccionado", period],
    ["Fechas incluidas (UTC)", coverage],
    ["Días incluidos", rows.length],
    ["Modelo seleccionado", model],
    ["Diferencia promedio (°C)", averageError],
  ];
  const notes = [
    ["Temperatura de referencia", "Temperatura máxima del día según NASA POWER para la zona seleccionada."],
    ["Temperatura pronosticada", "Temperatura máxima que el modelo estimó para el día siguiente."],
    ["Diferencia", "Distancia entre ambas temperaturas. Si la referencia es 26 °C y el pronóstico 24 °C, la diferencia es 2 °C."],
    ["Diferencia promedio", "Promedio de las diferencias de todos los días del filtro. Cuanto menor, más cerca estuvo el modelo de la referencia."],
    ["Fuente de referencia", "NASA POWER, variable de temperatura máxima diaria (T2M_MAX). La fuente representa un área de la cuadrícula meteorológica."],
  ];
  const wideRows = [1, 2, 11];
  const blocks = [];
  const wide = (row, value, style, height) => {
    blocks.push(`<row r="${row}" ht="${height}" customHeight="1">${stringCell("A", row, value, style)}</row>`);
  };
  wide(1, "Temperatura máxima diaria en La Libertad", 4, 31);
  wide(2, "Pronósticos evaluados con datos históricos. Abre la pestaña Datos diarios para ver cada fecha.", 5, 29);
  entries.forEach(([key, value], i) => {
    const row = i + 4;
    const format = key === "Diferencia promedio (°C)" ? 3 : 0;
    const cell = typeof value === "number" ? numberCell("B", row, value, format) : stringCell("B", row, value, 5);
    blocks.push(`<row r="${row}" ht="23" customHeight="1">${stringCell("A", row, key, 6)}${cell}</row>`);
  });
  wide(11, "Cómo leer los datos", 1, 24);
  notes.forEach(([key, value], i) => {
    const row = i + 12;
    blocks.push(`<row r="${row}" ht="35" customHeight="1">${stringCell("A", row, key, 6)}${stringCell("B", row, value, 5)}</row>`);
  });
  const merges = [...wideRows.map(row => `A${row}:C${row}`),
    ...[4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 16].map(row => `B${row}:C${row}`)];
  return `<worksheet xmlns="${sheetNamespace}"><dimension ref="A1:C16"/><sheetViews><sheetView showGridLines="0" tabSelected="1" workbookViewId="0"/></sheetViews><sheetFormatPr defaultRowHeight="15"/>${sheetColumns([31, 34, 39])}<sheetData>${blocks.join("")}</sheetData><mergeCells count="${merges.length}">${merges.map(ref => `<mergeCell ref="${ref}"/>`).join("")}</mergeCells></worksheet>`;
}

function predictionWorkbook(rows, site, model, period, predictionIndex) {
  const titles = ["Fecha (UTC)", "Lugar", "Temperatura de referencia (°C)",
    "Temperatura pronosticada (°C)", "Diferencia (°C)"];
  const columns = ["A", "B", "C", "D", "E"];
  const headings = titles.map((title, i) => stringCell(columns[i], 1, title, 1)).join("");
  let totalError = 0;
  const body = rows.map((r, i) => {
    const row = i + 2, date = Date.parse(r[0] + "T00:00:00Z") / 86400000 + 25569;
    const estimate = r[predictionIndex], error = Math.abs(r[1] - estimate);
    if (![date, r[1], estimate, error].every(Number.isFinite)) throw new Error("Fila con datos no numéricos.");
    totalError += error;
    return `<row r="${row}">${numberCell("A", row, date, 2)}${stringCell("B", row, site)}${numberCell("C", row, r[1], 3)}${numberCell("D", row, estimate, 3)}${numberCell("E", row, error, 3)}</row>`;
  }).join("");
  const range = "A1:E" + (rows.length + 1);
  return storedZip({
    "[Content_Types].xml": `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="${sheetType}"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="${sheetType}"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>`,
    "_rels/.rels": `<Relationships xmlns="${packageRelationships}"><Relationship Id="rId1" Type="${officeRelationships}/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    "xl/workbook.xml": `<workbook xmlns="${sheetNamespace}" xmlns:r="${officeRelationships}"><bookViews><workbookView activeTab="0"/></bookViews><sheets><sheet name="Resumen" sheetId="1" r:id="rId1"/><sheet name="Datos diarios" sheetId="2" r:id="rId2"/></sheets></workbook>`,
    "xl/_rels/workbook.xml.rels": `<Relationships xmlns="${packageRelationships}"><Relationship Id="rId1" Type="${officeRelationships}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="${officeRelationships}/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="${officeRelationships}/styles" Target="styles.xml"/></Relationships>`,
    "xl/styles.xml": workbookStyles(),
    "xl/worksheets/sheet1.xml": summarySheet(rows, site, model, period, totalError / rows.length),
    "xl/worksheets/sheet2.xml": `<worksheet xmlns="${sheetNamespace}"><dimension ref="${range}"/><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><sheetFormatPr defaultRowHeight="17"/>${sheetColumns([17, 21, 37, 38, 22])}<sheetData><row r="1" ht="25" customHeight="1">${headings}</row>${body}</sheetData><autoFilter ref="${range}"/></worksheet>`,
  });
}

function workbookStyles() {
  const font = (size, bold="", color="") =>
    `<font>${bold}<sz val="${size}"/>${color}<name val="Calibri"/></font>`;
  const fill = color => `<fill><patternFill patternType="solid"><fgColor rgb="${color}"/><bgColor indexed="64"/></patternFill></fill>`;
  const align = '<alignment vertical="center" wrapText="1"/>';
  const style = (num, fontId, fillId, flags="", alignment="") =>
    `<xf numFmtId="${num}" fontId="${fontId}" fillId="${fillId}" borderId="0" xfId="0"${flags}>${alignment}</xf>`;
  const accent = ' applyFont="1" applyFill="1" applyAlignment="1"';
  const white = '<color rgb="FFFFFFFF"/>';
  const styles = [style(0, 0, 0), style(0, 1, 2, accent, align), style(164, 0, 0, ' applyNumberFormat="1"'),
    style(165, 0, 0, ' applyNumberFormat="1"'), style(0, 2, 2, accent, align),
    style(0, 0, 0, ' applyAlignment="1"', align), style(0, 3, 3, accent, align)];
  return `<styleSheet xmlns="${sheetNamespace}"><numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="0.00"/></numFmts><fonts count="4">${font(11)}${font(11, "<b/>", white)}${font(16, "<b/>", white)}${font(11, "<b/>")}</fonts><fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${fill("FF153D35")}${fill("FFEAF3EE")}</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="${styles.length}">${styles.join("")}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;
}
