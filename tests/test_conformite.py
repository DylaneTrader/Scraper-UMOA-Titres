"""Respect du robots.txt (scripts/conformite.py), sans réseau."""

import conformite as C
import utils


def test_regles_robots():
    r = C.Robots("User-agent: *\nDisallow: /wp-admin/\nAllow: /wp-admin/admin-ajax.php\nCrawl-delay: 5\n")
    assert r.autorise("https://www.umoatitres.org/fr/courbe-des-taux/")
    assert not r.autorise("https://www.umoatitres.org/wp-admin/options.php")
    assert r.autorise("https://www.umoatitres.org/wp-admin/admin-ajax.php")
    assert r.crawl_delay == 5


def test_robots_injoignable_interdit_tout():
    assert not C.Robots(tout_interdit=True).autorise("https://www.brvm.org/fr/cours-obligations/0")


def test_session_des_scrapers_est_polie():
    assert isinstance(utils.session_http(), C.SessionPolie)
