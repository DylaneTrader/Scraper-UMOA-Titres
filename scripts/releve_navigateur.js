/*
 * releve_navigateur.js : relevé des données d'umoatitres.org depuis le navigateur.
 *
 * Depuis novembre 2026, umoatitres.org refuse les requêtes automatiques (Cloudflare).
 * Ce script s'exécute dans l'onglet d'une personne qui consulte le site : il lit les mêmes
 * flux JSON que les pages du site, puis télécharge un fichier unique
 * « umoa_releve_AAAA-MM-JJ.json.gz », à importer avec scripts/importer_releve.py.
 *
 * Règles reprises de conformite.py : robots.txt lu d'abord, arrêt si une adresse est
 * interdite, une seconde au moins entre deux requêtes. Rien n'est envoyé ailleurs que
 * vers le disque de la personne.
 *
 * Installation en favori : python scripts/importer_releve.py bookmarklet
 * (voir docs/releve_navigateur.md). Les commentaires de ce fichier sont retirés à la
 * génération du favori : n'utiliser que des commentaires en bloc.
 */
(async function releveUmoa() {
  /* Version du format de fichier : à incrémenter si la structure change (lue par l'importeur). */
  const FORMAT = "umoa-releve";
  const VERSION = 1;
  const POST_ID = 374;
  const FLUX = {
    courbes: "/wp-content/uploads/umoa-titres/courbes-taux.json",
    passe: "/wp-json/uemoa/v1/emissions?status=passe&post_id=" + POST_ID,
    avenir: "/wp-json/uemoa/v1/emissions?status=avenir&post_id=" + POST_ID,
    planifiee: "/wp-json/uemoa/v1/emissions?status=planifiee&post_id=" + POST_ID,
  };
  const PAUSE_MS = 1000;
  const PAUSES_503_MS = [20000, 60000];

  const attendre = (ms) => new Promise((ok) => setTimeout(ok, ms));
  const bandeau = document.createElement("div");
  bandeau.style.cssText = "position:fixed;top:12px;right:12px;z-index:2147483647;max-width:420px;"
    + "padding:12px 16px;background:#004080;color:#fff;font:14px/1.4 system-ui,sans-serif;"
    + "border-radius:8px;box-shadow:0 4px 16px rgba(0,0,0,.3);white-space:pre-line";
  const afficher = (texte) => { bandeau.textContent = "Relevé UMOA-Titres\n" + texte; };
  const fermer = (delai) => setTimeout(() => bandeau.remove(), delai);
  document.body.appendChild(bandeau);

  /* Interprétation du robots.txt (RFC 9309) pour l'agent « * », comme conformite.Robots. */
  function reglesRobots(texte) {
    const groupes = [];
    let courant = null;
    let dansRegles = false;
    for (const brute of texte.split(/\r?\n/)) {
      const ligne = brute.split("#")[0].trim();
      const i = ligne.indexOf(":");
      if (i < 0) continue;
      const cle = ligne.slice(0, i).trim().toLowerCase();
      const valeur = ligne.slice(i + 1).trim();
      if (cle === "user-agent") {
        if (courant === null || dansRegles) {
          courant = { agents: [], regles: [] };
          groupes.push(courant);
          dansRegles = false;
        }
        courant.agents.push(valeur.toLowerCase());
      } else if (courant !== null && (cle === "allow" || cle === "disallow")) {
        dansRegles = true;
        if (valeur) courant.regles.push([cle === "allow", valeur]);
      }
    }
    return groupes.filter((g) => g.agents.includes("*")).flatMap((g) => g.regles);
  }

  function autorise(regles, chemin) {
    let meilleur = null;
    for (const [permis, motif] of regles) {
      const fin = motif.endsWith("$");
      const corps = (fin ? motif.slice(0, -1) : motif)
        .replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*");
      if (new RegExp("^" + corps + (fin ? "$" : "")).test(chemin)) {
        const rang = [motif.length, permis ? 1 : 0];
        if (meilleur === null || rang[0] > meilleur[0] || (rang[0] === meilleur[0] && rang[1] > meilleur[1])) {
          meilleur = rang;
        }
      }
    }
    return meilleur === null || meilleur[1] === 1;
  }

  async function lireJson(chemin) {
    for (let tentative = 0; tentative <= PAUSES_503_MS.length; tentative++) {
      const reponse = await fetch(chemin, { credentials: "same-origin", cache: "no-store" });
      if (reponse.status === 503 && tentative < PAUSES_503_MS.length) {
        afficher(`Données en préparation côté site (503), nouvel essai dans ${PAUSES_503_MS[tentative] / 1000} s…`);
        await attendre(PAUSES_503_MS[tentative]);
        continue;
      }
      if (!reponse.ok) throw new Error(`HTTP ${reponse.status} sur ${chemin}`);
      return await reponse.json();
    }
    throw new Error(`HTTP 503 répété sur ${chemin}`);
  }

  function arrondi(x) { return Math.round(x * 100) / 100; }

  function empreinteEmissions(donnees) {
    const lignes = donnees.rows || [];
    return {
      lignes: lignes.length,
      isin: lignes.filter((r) => r.isin).length,
      montant: arrondi(lignes.reduce((s, r) => s + (Number(r.mt) || 0), 0)),
      montant_retenu: arrondi(lignes.reduce((s, r) => s + (Number(r.mr) || 0), 0)),
      derniere_operation: lignes.reduce((m, r) => Math.max(m, Number(r.ref) || 0), 0),
    };
  }

  try {
    if (!/(^|\.)umoatitres\.org$/.test(location.hostname)) {
      throw new Error("ouvrez d'abord https://umoatitres.org dans cet onglet, puis relancez le favori.");
    }
    afficher("Lecture du robots.txt…");
    const robots = await fetch("/robots.txt", { cache: "no-store" });
    if (robots.status === 401 || robots.status === 403 || robots.status >= 500) {
      throw new Error(`robots.txt inaccessible (HTTP ${robots.status}) : relevé arrêté, rien n'est lu.`);
    }
    const regles = robots.ok ? reglesRobots(await robots.text()) : [];
    const interdits = Object.values(FLUX).filter((chemin) => !autorise(regles, chemin));
    if (interdits.length) {
      throw new Error("robots.txt interdit : " + interdits.join(", ") + ". Relevé arrêté.");
    }

    const flux = {};
    for (const [nom, chemin] of Object.entries(FLUX)) {
      afficher(`Lecture du flux « ${nom} »… (le site met jusqu'à 2 minutes par flux `
        + `d'émissions : laisser l'onglet ouvert, 5 à 6 minutes en tout)`);
      await attendre(PAUSE_MS);
      flux[nom] = await lireJson(chemin);
    }

    const courbes = Array.isArray(flux.courbes) ? flux.courbes : [];
    const empreinte = {
      courbes: {
        publications: courbes.length,
        derniere_date: courbes.map((p) => p.date || "").sort().pop() || "",
        points: courbes.reduce((s, p) => s + (p.post_datas || [])
          .reduce((t, b) => t + (b.datas || []).length, 0), 0),
      },
      passe: empreinteEmissions(flux.passe),
      avenir: empreinteEmissions(flux.avenir),
      planifiee: empreinteEmissions(flux.planifiee),
    };
    const maintenant = new Date();
    const releve = {
      format: FORMAT,
      version: VERSION,
      releve_le: maintenant.toISOString(),
      source: location.origin,
      navigateur: navigator.userAgent,
      robots: { statut_http: robots.status, regles_agent_etoile: regles.length },
      empreinte,
      flux,
    };

    afficher("Compression…");
    const flot = new Blob([JSON.stringify(releve)]).stream().pipeThrough(new CompressionStream("gzip"));
    const fichier = await new Response(flot).blob();
    const jour = maintenant.toISOString().slice(0, 10);
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(fichier);
    lien.download = `umoa_releve_${jour}.json.gz`;
    document.body.appendChild(lien);
    lien.click();
    setTimeout(() => { URL.revokeObjectURL(lien.href); lien.remove(); }, 10000);

    afficher(`Fichier ${lien.download} téléchargé (${Math.round(fichier.size / 1024)} Ko).\n`
      + `Courbes : ${empreinte.courbes.publications} publications, dernière au ${empreinte.courbes.derniere_date}.\n`
      + `Émissions passées : ${empreinte.passe.lignes} lignes ; à venir : ${empreinte.avenir.lignes} ; `
      + `planifiées : ${empreinte.planifiee.lignes}.`);
    fermer(15000);
  } catch (erreur) {
    bandeau.style.background = "#a61b1b";
    afficher("Échec : " + (erreur && erreur.message ? erreur.message : erreur));
    fermer(30000);
  }
})();
