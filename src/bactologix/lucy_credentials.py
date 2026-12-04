"""Lucy's per-user API key, outside the workspace, with POSIX owner-only access."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import stat

from . import channels


FILENAME = 'lucy-openai.key'
MAX_BYTES = 4096


class CredentialError(ValueError):
    """A message safe to display in Lucy settings."""


def _folder():
    # Dev redirects XDG_CONFIG_HOME into its workspace, which can be exported.
    name = 'bactologix-dev' if channels.current() == 'dev' else 'bactologix'
    return Path.home() / '.config' / name


@contextmanager
def _directory(create=False):
    folder = _folder()
    if os.name != 'posix' or not hasattr(os, 'O_NOFOLLOW'):
        raise CredentialError('Save the key from the Linux or WSL Bactologix installation.')
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    opened = []
    try:
        fd = os.open(folder.parent.parent, flags)
        opened.append(fd)
        home_info = os.fstat(fd)
        if home_info.st_uid != os.geteuid() or home_info.st_mode & 0o022:
            raise CredentialError('The account home directory must be owned by the current user '
                                  'and writable only by that user.')
        for path in (folder.parent, folder):
            if create:
                try:
                    os.mkdir(path.name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            try:
                fd = os.open(path.name, flags, dir_fd=fd)
            except FileNotFoundError:
                yield None
                return
            opened.append(fd)
            info = os.fstat(fd)
            forbidden = 0o077 if path == folder else 0o022
            if info.st_uid != os.geteuid() or info.st_mode & forbidden:
                raise CredentialError(f'Check ownership and permissions on {path}. '
                                      'The Lucy settings directory requires mode 0700 and a private owner.')
        yield fd
    except OSError:
        raise CredentialError(f'Could not access Lucy settings at {folder}. '
                              'Check directory ownership, permissions and symbolic links.') from None
    finally:
        for fd in reversed(opened):
            os.close(fd)


def _validate_info(info):
    # A reader that already opened the old key may see zero links during rotation.
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink > 1 or
            info.st_uid != os.geteuid() or info.st_mode & 0o077):
        raise CredentialError(f'The saved key at {_folder() / FILENAME} must be an owner-only '
                              'regular file (mode 0600). Check ownership or remove it and save again.')


def _key_info(directory):
    if directory is None:
        return None
    try:
        info = os.stat(FILENAME, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    _validate_info(info)
    return info


def _key_bytes(key):
    if not isinstance(key, str):
        raise CredentialError('Enter a complete OpenAI API key.')
    value = key.strip()
    if not 1 <= len(value) <= MAX_BYTES or not value.isascii() or not all('!' <= c <= '~' for c in value):
        raise CredentialError('Enter a complete OpenAI API key without spaces or line breaks.')
    return value.encode('ascii')


def status():
    result = {'available': True, 'saved': False, 'storage': str(_folder() / FILENAME), 'detail': ''}
    try:
        with _directory() as directory:
            result['saved'] = _key_info(directory) is not None
    except CredentialError as exc:
        result.update(available=False, detail=str(exc))
    return result


def save(key):
    value = _key_bytes(key)
    with _directory(create=True) as directory:
        _key_info(directory)
        tmp = '.lucy-key-' + secrets.token_hex(16)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, 'wb') as output:
                _validate_info(os.fstat(output.fileno()))
                output.write(value)
                output.flush()
                os.fsync(output.fileno())
            os.replace(tmp, FILENAME, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(tmp, dir_fd=directory)
            except FileNotFoundError:
                pass


def retrieve():
    with _directory() as directory:
        if directory is None:
            return None
        try:
            fd = os.open(FILENAME, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, 'rb') as source:
            _validate_info(os.fstat(source.fileno()))
            value = source.read(MAX_BYTES + 1)
        if not 1 <= len(value) <= MAX_BYTES or any(b < 33 or b > 126 for b in value):
            raise CredentialError('The saved OpenAI key is unreadable. Replace it in Lucy settings.')
        return value.decode('ascii')


def remove():
    with _directory() as directory:
        if directory is not None:
            try:
                os.unlink(FILENAME, dir_fd=directory)
            except FileNotFoundError:
                pass
