import os
import sys
import getpass
import tempfile

from user_settings import PRIVATE_DIR

FILE_KEY_GROQ = str(PRIVATE_DIR / "env")


def _read_key_of_file(path,variable="GROQ_API_KEY"):
    """Read a variable (GROQ_API_KEY by default) from a KEY=value file. Accept a leading
    "export ", quotes and comments starting with #.
    """

    if not os.path.isfile(path):
        return ""

    try:

        mode = os.stat(path).st_mode & 0o777

        if mode & 0o077:

            print(
                f"[!] {path} está legível por outros usuários "
                f"(permissão {oct(mode)}). Recomendo: "
                f"chmod 600 {path}"
            )

        with open(path,"r",encoding="utf-8") as f:

            for line in f:

                line = line.strip()

                if not line or line.startswith("#"):
                    continue

                if line.startswith("export "):
                    line = line[len("export "):].strip()

                name,separator,value = line.partition("=")

                if separator and name.strip() == variable:
                    return value.strip().strip("\"'")

    except Exception as e:
        print(f"[!] Não consegui ler {path}: {e}")

    return ""


def _save_key_in_file(path,key,variable="GROQ_API_KEY"):

    os.makedirs(os.path.dirname(path),mode=0o700,exist_ok=True)

    # Preserve the other lines in the file (for example, search API keys);
    # replace only the GROQ_API_KEY line.
    other_lines = []

    try:

        with open(path,"r",encoding="utf-8") as f:

            for line in f.read().splitlines():

                clear = line.strip()

                if clear.startswith("export "):
                    clear = clear[len("export "):].strip()

                if clear.partition("=")[0].strip() != variable:
                    other_lines.append(line)

    except OSError:
        pass

    other_lines.append(f'{variable}="{key}"')

    # Publish the complete file atomically with owner-only permissions.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                     dir=os.path.dirname(path), delete=False) as f:
        try:
            f.write("\n".join(other_lines) + "\n")
            f.flush()
            os.replace(f.name, path)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)


def save_groq_key(key):
    if not key or not key.isascii() or not all(c.isalnum() or c in "_-" for c in key):
        raise ValueError("Enter a valid Groq API key.")
    _save_key_in_file(FILE_KEY_GROQ, key)


def save_tavily_key(key):
    if not key or not key.isascii() or not all(c.isalnum() or c in "_-" for c in key):
        raise ValueError("Enter a valid Tavily API key.")
    _save_key_in_file(FILE_KEY_GROQ, key, "TAVILY_API_KEY")


def load_key_optional(variable):
    """Look up an optional key such as TAVILY_API_KEY in the environment or configuration
    file without prompting.
    """

    key = os.environ.get(variable,"").strip()

    if key:
        return key

    return _read_key_of_file(FILE_KEY_GROQ,variable)


def load_key_groq():
    """Try the environment, then the configuration file. Otherwise prompt once in the
    terminal without echo and save the key for future runs.
    """

    key = os.environ.get("GROQ_API_KEY","").strip()

    if key:
        return key

    key = _read_key_of_file(FILE_KEY_GROQ)

    if key:
        return key

    if not sys.stdin.isatty():
        return ""

    print(
        "\nNenhuma chave do Groq encontrada. Cole a sua (grátis em "
        "https://console.groq.com/keys).\n"
        f"Ela será salva em {FILE_KEY_GROQ} (permissão 600) "
        "e você não precisará digitar de novo."
    )

    try:
        key = getpass.getpass("GROQ_API_KEY: ").strip()
    except (EOFError,KeyboardInterrupt):
        return ""

    if key:

        try:
            _save_key_in_file(FILE_KEY_GROQ,key)
            print(f"✓ Chave salva em {FILE_KEY_GROQ}")
        except Exception as e:
            print(f"[!] Não consegui salvar a chave: {e}")

    return key


def _check_key():
    from groq import APIError, AuthenticationError, Groq
    from config import GROQ_MODEL

    key = sys.stdin.read().strip()
    if not key:
        print("Enter a Groq API key.")
        return 1
    try:
        with Groq(api_key=key, timeout=8, max_retries=0) as client:
            client.models.retrieve(GROQ_MODEL)
    except AuthenticationError:
        print("Groq rejected this key. Check that it was copied correctly.")
        return 1
    except APIError:
        print("Could not verify access to LIA's model. Check your connection and try again.")
        return 1
    print("Groq key verified.")
    return 0


if __name__ == "__main__":
    sys.exit(_check_key() if sys.argv[1:] == ["--check"] else 2)
