# crueltouch

Live website [here](https://tchiiz.com/)

## Setup

Clone the repository:

```sh
git clone https://github.com/adamspd/crueltouch.git
cd crueltouch
```

Create a virtual environment and install the dependencies:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Set a secret key (required; see `crueltouch/settings.py`):

```sh
export SECRET_KEY_VALUE="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
```

Apply migrations and start the development server:

```sh
python manage.py migrate
python manage.py runserver
```

Then navigate to `http://127.0.0.1:8000/`.

## Tests

```sh
python manage.py test
```
