"""Project-scoped comparison and team jobs. No system-access profile is used."""

import os
import re
import signal
import subprocess

import workspace_guard as guard
from process_io import collect

QUOTA = re.compile(
    r'quota (?:exceeded|exhausted)|rate.?limit(?:ed| exceeded)?|'
    r'usage limit|resource_exhausted|insufficient (?:credits|quota)|too many requests|'
    r'лимит (?:исчерпан|превышен)',
    re.I,
)


def is_quota_error(text):
    return bool(QUOTA.search(text or ''))


def stop_process(process):
    if process.poll() is not None:
        return
    try:
        if os.name == 'posix':
            os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(
                ['taskkill', '/PID', str(process.pid), '/T', '/F'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            if process.poll() is None:
                process.kill()
    except (OSError, subprocess.SubprocessError):
        try:
            process.kill()
        except OSError:
            pass


def read_only_command(provider, command):
    cmd = list(command)
    if provider == 'Codex' and '--sandbox' in cmd:
        cmd[cmd.index('--sandbox') + 1] = 'read-only'
    elif provider == 'Google' and '--mode' in cmd:
        cmd[cmd.index('--mode') + 1] = 'plan'
    elif provider == 'Kiro':
        cmd = [arg for arg in cmd if not arg.startswith('--trust-tools=')]
        cmd.append('--trust-tools=fs_read,grep,glob')
    return cmd


def invoke(provider, command, prompt, workspace, cancel, isolate=False, data=None, on_start=None):
    args = list(command)
    if provider == 'Google':
        args.append(prompt)
    if isolate:
        import sandbox

        args = sandbox.command(args, provider, data, workspace)
    process = subprocess.Popen(
        args,
        cwd=workspace,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=os.name == 'posix',
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if on_start:
        on_start(process)
    out, err = collect(
        process, '' if provider == 'Google' else prompt, cancel, lambda: stop_process(process)
    )
    if cancel.is_set():
        raise ValueError('Остановлено пользователем.')
    if process.returncode or not out.strip():
        raise ValueError(
            ((err.strip() + '\n' + out.strip()).strip() or f'Код {process.returncode}')[:4000]
        )
    return out.strip()


def create_workspace(project, data):
    return guard.create_run(project, data)


def finish_run(run, state):
    guard.mark_state(run, state)


def run_readonly(provider, command, prompt, project, data, cancel, isolate=False):
    run = create_workspace(project, data)
    try:
        answer = invoke(
            provider,
            read_only_command(provider, command),
            prompt,
            run / 'workspace',
            cancel,
            isolate,
            data,
        )
        finish_run(run, 'no_changes')
        return answer
    except Exception:
        finish_run(run, 'failed')
        raise


def run_team(stages, prompt, project, data, cancel, isolate=False):
    """Stages are (provider, command, role). All work stays in one reviewable copy."""
    run = create_workspace(project, data)
    reports = []
    try:
        for provider, command, role in stages:
            if cancel.is_set():
                raise ValueError('Остановлено пользователем.')
            cmd = (
                command if role in ('Разработка', 'Тесты') else read_only_command(provider, command)
            )
            role_instruction = {
                'Разработка': 'Реализуй задачу в рабочей копии.',
                'Проверка': 'Проверь изменения, перечисли ошибки и риски. Файлы не меняй.',
                'Тесты': 'Добавь подходящие тесты и запусти доступные проверки.',
            }[role]
            instruction = (
                f'Роль: {role}. Задача: {prompt}\n'
                f'{role_instruction} Работай только с текущей рабочей копией.\n'
                + '\n'.join(reports)[-12000:]
            )
            answer = invoke(provider, cmd, instruction, run / 'workspace', cancel, isolate, data)
            reports.append(f'{role} · {provider}\n{answer[:6000]}')
        finish_run(run, 'ready')
        return str(run), '\n\n'.join(reports)
    except Exception:
        finish_run(run, 'failed')
        raise


def chat_job(attempts, prompt, project, data, cancel, isolate, on_start, notice):
    """Retry only quota failures, always in a fresh workspace."""
    last_error = 'Нет доступных агентов.'
    for provider, command in attempts:
        if cancel.is_set():
            return provider, '', 'Запрос остановлен.', ''
        run = create_workspace(project, data)
        try:
            answer = invoke(
                provider, command, prompt, run / 'workspace', cancel, isolate, data, on_start
            )
            finish_run(run, 'ready')
            return provider, answer, '', str(run)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            finish_run(run, 'failed')
            last_error = str(exc)
            if cancel.is_set() or not is_quota_error(last_error):
                return provider, '', last_error, ''
            notice(f'{provider}: лимит исчерпан.')
    return attempts[-1][0] if attempts else '', '', last_error, ''
