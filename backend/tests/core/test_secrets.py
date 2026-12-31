"""What counts as a secret by its form. None of these ever opened anything."""

import pytest

from dobby.core.secrets import PASSWORD, PRIVATE_KEY, PROVIDER_KEY, TOKEN, find_secrets, key_lines
from tests.support import documents


def found(text: str) -> list[tuple[str, str]]:
    return [(each.kind, text[each.start : each.end]) for each in find_secrets(text)]


@pytest.mark.parametrize(
    ("text", "kind", "value"),
    [
        ("DB_PASSWORD=hunter2hunter2\nDEBUG=true", PASSWORD, "hunter2hunter2"),
        ("DB_PASSWORD=SummerHoliday24", PASSWORD, "SummerHoliday24"),
        ("DB_PASSWORD=my_S3cr3t!Pa55", PASSWORD, "my_S3cr3t!Pa55"),
        ("PASSWORD=$2b$12$KJHkjhKJHkjh", PASSWORD, "$2b$12$KJHkjhKJHkjh"),
        ("STRIPE_KEY=a\"b'c,d;e(9  # live", TOKEN, "a\"b'c,d;e(9"),
        ("password='mySecret99'", PASSWORD, "mySecret99"),
        ("password: Tr0ub4dor&3  # do not tell", PASSWORD, "Tr0ub4dor&3"),
        (r'{"source": "token = \"Zx91kfQ0dkfj29\""}', TOKEN, "Zx91kfQ0dkfj29"),
        ("<password>Zx81-kilo-9</password>", PASSWORD, "Zx81-kilo-9"),
        ("Server=db;Password=Abc12345;User=sa", PASSWORD, "Abc12345"),
        ("postgres://bob:s3cr3tpass@db/shop", PASSWORD, "s3cr3tpass"),
        ('{"client_secret": "aGhTkLmNoPqRsTuV"}', TOKEN, "aGhTkLmNoPqRsTuV"),
        ("SECRET_KEY = 'django-insecure-9x!k2'", TOKEN, "django-insecure-9x!k2"),
        ("curl -H 'Authorization: Bearer abcdef0123456789'", TOKEN, "abcdef0123456789"),
        ("key id AKIAIOSFODNN7EXAMPLE, he said", TOKEN, "AKIAIOSFODNN7EXAMPLE"),
        ("use glpat-0123456789abcdefghij", TOKEN, "glpat-0123456789abcdefghij"),
        ("use sk-ant-api03-abcdefghijklm1234.", PROVIDER_KEY, "sk-ant-api03-abcdefghijklm1234"),
        ("KENNWORT = 'Fr3ibad#77'", PASSWORD, "Fr3ibad#77"),
        ("mot_de_passe: Citr0n!88", PASSWORD, "Citr0n!88"),
        ("$db_pass = 'Xk29!mmQ';", PASSWORD, "Xk29!mmQ"),
        ("Usuario: ana\nClave: Lim0n-verde7", PASSWORD, "Lim0n-verde7"),
        ('requests.get(url, auth=("ana", "Wint3r-2025!"))', PASSWORD, "Wint3r-2025!"),
        ("s.auth = HTTPBasicAuth('ana', 'Wint3r-2025!')", PASSWORD, "Wint3r-2025!"),
        ("curl -s -u ana:Wint3r-2025! https://x.example", PASSWORD, "Wint3r-2025!"),
        ("curl https://x.example \\\n  --user 'ana:Wint3r-2025!'", PASSWORD, "Wint3r-2025!"),
        ('requests.get(url, auth=(user, "Wint3r-2025!"))', PASSWORD, "Wint3r-2025!"),
        ("curl -sSu ana:Wint3r-2025! https://x.example", PASSWORD, "Wint3r-2025!"),
        ("curl --proxy-user ana:Wint3r-2025! x.example", PASSWORD, "Wint3r-2025!"),
        ("curl -u 'ana:cold wint3r' https://x.example", PASSWORD, "cold wint3r"),
        ('curl -u "ana:it\'s a wint3r" https://x.example', PASSWORD, "it's a wint3r"),
        ("curl -u ana:'cold wint3r' https://x.example", PASSWORD, "cold wint3r"),
        ("curl -u ana:cold\\ wint3r https://x.example", PASSWORD, "cold\\ wint3r"),
        ('curl -u "ana:a \\"cold\\" wint3r" x.example', PASSWORD, 'a \\"cold\\" wint3r'),
        ("curl -u 'ana:my old horse battery' x.example", PASSWORD, "my old horse battery"),
        ('curl --user ana:"Wint3r-2025!" https://x.example', PASSWORD, "Wint3r-2025!"),
        ('smtp.login("me@firma.example", "Wint3r-2025!")', PASSWORD, "Wint3r-2025!"),
        ("OPENAI_API_KEY=sk-proj-Abc_123-defghijkl", PROVIDER_KEY, "sk-proj-Abc_123-defghijkl"),
    ],
)  # fmt: skip
def test_common_secrets_are_found_with_nothing_around_them(text, kind, value):
    assert found(text) == [(kind, value)]


@pytest.mark.parametrize(
    "text",
    [
        "password: admin",
        "La clave: administrador",
        "Palabras clave: transporte2030, COVID-19-Madrid",
        "Palabra clave: Industria-4.0",
        'auth=("user", "your-password")',
        'curl -u "$USER:$PASSWORD" https://x.example',
        "curl -u ana https://x.example:8443/v1/orders",
        'curl -u "ana:your password here" https://x.example',
        "curl -u 'ana:$PASSWORD' -H 'Accept: text/csv' https://x.example",
        "sudo -u postgres:Wint3r-2025 psql",
        "bypass: Route66-north",
        'login(request, "accounts/login.html")',
        "password=administrator",
        "PASSWORD_MIN_LENGTH=12345678901",
        "max_tokens: 40960000",
        "token = get_token(request)",
        "password = user.password_hash",
        "const token = accessToken;",
        "api_key: _AzureApiKeyT | None = None",
        'headers["token"] = config["token_from_file1"]',
        '"token": "access_token"',
        'autocomplete="new-password"',
        "secret: ${VAULT_SECRET1}",
        "API_KEY=<your key 12345>",
        "password: 'Passwort eingeben'",
        "DB_PASSWORD=$VAULT_PASSWORD1",
        "DB_PASSWORD=%VAULT_PASSWORD1%",
        "password: my-secret-password-1",
        "password=xxxxxxxx1234",
        "API_KEY=your-key-1234",
        "SECRET=changeme1234",
        "a-sk-ant-api03-abcdefghijklm1234",
        "STRIPE_PUBLIC_KEY=pk_0123456789",
        "-----BEGIN PRIVATE KEY-----\nyour key here",
    ],
)
def test_words_names_and_blanks_are_left_alone(text):
    assert found(text) == []


def test_a_private_key_is_found_however_its_lines_are_written():
    key = documents.private_key(32)
    lines = key.splitlines()
    ways = {
        "plain": key,
        "numbered": "\n".join(f"{number:4} | {line}" for number, line in enumerate(lines, 1)),
        "diff": "\n".join(f"+{line}" for line in lines),
        "in JSON": key.replace("\n", "\\n"),
        "cut off": "\n".join(lines[:20]),
    }
    for way, text in ways.items():
        [(kind, value)] = found(f"before\n{text}\nafter")
        assert kind == PRIVATE_KEY, way
        assert key_lines(value) == lines[1 : 20 if way == "cut off" else -1], way


def test_a_long_text_does_not_take_long():
    """Made to lead the search into dead ends."""
    for text in ("a_" * 500_000, "-----BEGIN PRIVATE KEY-----" * 20_000, "password" + " " * 10**6):
        assert find_secrets(text) == []
