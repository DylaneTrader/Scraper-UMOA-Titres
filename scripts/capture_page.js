/*
 * capture_page.js : capture de la page d'umoatitres.org ouverte dans le navigateur.
 *
 * Depuis le 25/11/2026, le robots.txt d'umoatitres.org interdit /wp-json/ aux programmes :
 * ni la collecte de nuit ni le favori de relevé (releve_navigateur.js) ne lisent plus les
 * émissions du marché primaire ni le calendrier. Ce favori-ci ne fait AUCUNE requête : il lit
 * seulement ce que la page affichée par la personne contient déjà (tableaux, listes de
 * définitions, texte), une page par clic, sans naviguer ni paginer, puis télécharge un
 * fichier « umoa_capture_AAAA-MM-JJ_HHMMSS_<page>.json.gz », à déposer dans data/releves/
 * (importé par scripts/importer_capture.py via le workflow « Import d'un relevé navigateur »).
 *
 * Une table paginée (« Suivant », « 1 2 3 ») n'expose que ses lignes affichées : choisir
 * d'abord, dans la page, l'affichage du plus grand nombre de lignes, ou cliquer une fois par
 * page de la table.
 *
 * Installation en favori : python scripts/importer_releve.py bookmarklet capture
 * (voir docs/releve_navigateur.md). Les commentaires de ce fichier sont retirés à la
 * génération du favori : n'utiliser que des commentaires en bloc.
 */
(async function captureUmoa() {
  /* Version du format de fichier : à incrémenter si la structure change (lue par l'importeur). */
  const FORMAT = "umoa-capture";
  const VERSION = 1;
  const TEXTE_MAX = 400000;

  const bandeau = document.createElement("div");
  bandeau.style.cssText = "position:fixed;top:12px;right:12px;z-index:2147483647;max-width:440px;"
    + "padding:12px 16px;background:#004080;color:#fff;font:14px/1.4 system-ui,sans-serif;"
    + "border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.3);white-space:pre-line";
  const afficher = (texte) => { bandeau.textContent = "Capture UMOA-Titres\n" + texte; };
  const fermer = (delai) => setTimeout(() => bandeau.remove(), delai);
  document.body.appendChild(bandeau);

  if (!/(^|\.)umoatitres\.org$/.test(location.hostname)) {
    afficher("Ce favori ne fonctionne que sur une page d'umoatitres.org.");
    fermer(8000);
    return;
  }

  const propre = (texte) => String(texte || "").replace(/[\s  ]+/g, " ").trim();
  const texteDe = (el) => propre(el ? (el.innerText || el.textContent) : "");
  const visible = (el) => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
  const absolue = (href) => { try { return new URL(href, location.href).href; } catch (e) { return ""; } };

  try {
    afficher("Lecture de la page…");
    const titres = Array.from(document.querySelectorAll("h1,h2,h3,h4,h5,[role=heading]"));
    const titreAvant = (el) => {
      let dernier = "";
      for (const t of titres) {
        if (t.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) dernier = texteDe(t);
        else break;
      }
      return dernier;
    };

    const tableaux = [];
    for (const table of document.querySelectorAll("table")) {
      if (table.querySelector("table")) continue;
      const lignesTr = Array.from(table.querySelectorAll("tr"));
      if (!lignesTr.length) continue;
      let entetes = [];
      let debut = 0;
      const enTete = table.querySelector("thead tr:last-child");
      if (enTete) {
        entetes = Array.from(enTete.children).map(texteDe);
        debut = lignesTr.indexOf(enTete) + 1;
      } else if (lignesTr[0].querySelector("th") && !lignesTr[0].querySelector("td")) {
        entetes = Array.from(lignesTr[0].children).map(texteDe);
        debut = 1;
      }
      const lignes = [];
      for (const tr of lignesTr.slice(debut)) {
        if (tr.closest("thead") || tr.closest("tfoot")) continue;
        const cellules = Array.from(tr.children);
        if (!cellules.length) continue;
        const ligne = {
          cellules: cellules.map(texteDe),
          liens: Array.from(tr.querySelectorAll("a[href]")).map((a) => absolue(a.getAttribute("href")))
            .filter((h) => h && !h.startsWith("javascript:")),
          masquee: !visible(tr),
        };
        const etiquettes = cellules.map((c) => propre(c.getAttribute("data-label") || c.getAttribute("data-title")));
        if (etiquettes.some((e) => e)) ligne.etiquettes = etiquettes;
        if (ligne.cellules.some((c) => c)) lignes.push(ligne);
      }
      if (!lignes.length) continue;
      tableaux.push({
        titre: titreAvant(table),
        legende: texteDe(table.querySelector("caption")),
        identifiant: table.id || "",
        masque: !visible(table),
        entetes,
        lignes,
      });
    }

    const definitions = [];
    for (const dl of document.querySelectorAll("dl")) {
      let terme = "";
      for (const el of dl.children) {
        if (el.tagName === "DT") terme = texteDe(el);
        else if (el.tagName === "DD" && terme) definitions.push({ terme, valeur: texteDe(el) });
      }
    }

    const pagination = !!document.querySelector(
      ".dataTables_paginate,.pagination,.page-numbers,nav[aria-label*=agination],[class*=paginat]");
    const zone = document.querySelector("main") || document.querySelector("article")
      || document.querySelector(".entry-content") || document.body;
    const texte = texteDe(zone).slice(0, TEXTE_MAX);

    const maintenant = new Date();
    const nbLignes = tableaux.reduce((n, t) => n + t.lignes.length, 0);
    const capture = {
      format: FORMAT,
      version: VERSION,
      capture_le: maintenant.toISOString(),
      page: {
        url: location.href,
        titre: propre(document.title),
        h1: texteDe(document.querySelector("h1")),
        langue: document.documentElement.lang || "",
      },
      navigateur: navigator.userAgent,
      pagination,
      empreinte: {
        tableaux: tableaux.length,
        lignes: nbLignes,
        cellules: tableaux.reduce((n, t) => n + t.lignes.reduce((m, l) => m + l.cellules.length, 0), 0),
        definitions: definitions.length,
      },
      tableaux,
      definitions,
      texte,
    };

    const json = JSON.stringify(capture);
    let fichier = new Blob([json], { type: "application/json" });
    let extension = "json";
    if (typeof CompressionStream === "function") {
      const flot = fichier.stream().pipeThrough(new CompressionStream("gzip"));
      fichier = await new Response(flot).blob();
      extension = "json.gz";
    }
    const iso = maintenant.toISOString();
    const page = (location.pathname.split("/").filter((s) => s).pop() || "accueil")
      .toLowerCase().replace(/[^a-z0-9-]+/g, "-").slice(0, 60);
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(fichier);
    lien.download = `umoa_capture_${iso.slice(0, 10)}_${iso.slice(11, 19).replace(/:/g, "")}_${page}.${extension}`;
    document.body.appendChild(lien);
    lien.click();
    setTimeout(() => { URL.revokeObjectURL(lien.href); lien.remove(); }, 10000);

    let message = `Fichier ${lien.download} téléchargé (${Math.max(1, Math.round(fichier.size / 1024))} Ko).\n`
      + `${tableaux.length} tableau(x), ${nbLignes} ligne(s) lue(s) dans la page.`;
    if (!nbLignes) message += "\nAucun tableau dans cette page : le texte est gardé, à vérifier à l'import.";
    if (pagination) message += "\nLa page est paginée : seules les lignes affichées sont prises. "
      + "Afficher plus de lignes dans la page, ou capturer chaque page de la table.";
    afficher(message);
    fermer(pagination || !nbLignes ? 20000 : 12000);
  } catch (exc) {
    afficher("Capture interrompue : " + (exc && exc.message ? exc.message : exc));
    fermer(15000);
  }
})();
