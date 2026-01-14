#!/usr/bin/env python3
"""
VSCode Server 离线部署工具 (交互式 WinSCP 集成版)

功能：
1. 交互式输入服务器地址、用户名、密码。
2. 自动获取本地 VSCode 的 Commit ID (或手动输入)。
3. 下载对应的 Server 和 CLI 文件。
4. 自动打包 WinSCP 进行上传和安装。
"""

import os
import sys
import json
import subprocess
import shutil
import getpass  # 用于隐藏密码输入
try:
    import requests
    from tqdm import tqdm
except ImportError:
    print("请安装必要的依赖：pip install requests tqdm")
    input("按回车键退出...")
    sys.exit(1)


def find_winscp():
    """查找 WinSCP.com 的路径，优先查找打包后的临时资源"""
    
    # 1. 如果是在 PyInstaller 打包后的 EXE 中运行，从临时目录查找
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS
        bundled_winscp = os.path.join(base_path, 'WinSCP.com')
        if os.path.exists(bundled_winscp):
            print("✓ 使用内置的 WinSCP")
            return bundled_winscp
    
    # 2. 如果是开发环境运行（Python 脚本），则从本地目录查找
    if os.path.exists('WinSCP.com'):
        print("✓ 使用当前目录的 WinSCP")
        return os.path.abspath('WinSCP.com')

    # 3. 尝试从系统 PATH 和安装目录查找
    possible_paths = [
        r"C:\Program Files (x86)\WinSCP\WinSCP.com",
        r"C:\Program Files\WinSCP\WinSCP.com",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\WinSCP\WinSCP.com")
    ]
    
    try:
        subprocess.run(["WinSCP.com", "/version"], capture_output=True, check=True, timeout=2)
        return "WinSCP.com"
    except Exception:
        pass

    for path in possible_paths:
        if os.path.exists(path):
            return path
    
    return None


def get_vscode_commit_id():
    """获取本地 VSCode 的 commit_id"""
    print("正在检测本地 VSCode 版本...")
    if sys.platform == 'win32':
        username = os.getenv('USERNAME', '')
        possible_paths = [
            fr"C:\Users\{username}\AppData\Local\Programs\Microsoft VS Code\resources\app\product.json",
            r"C:\Program Files\Microsoft VS Code\resources\app\product.json",
        ]
        for path in possible_paths:
            if os.path.exists(path):
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        return json.load(f).get('commit')
                except: pass
        
        try:
            res = subprocess.run(['code', '--version'], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                return res.stdout.split('\n')[1].strip()
        except: pass
    elif sys.platform == 'darwin':
        try:
            with open("/Applications/Visual Studio Code.app/Contents/Resources/app/product.json", 'r') as f:
                return json.load(f).get('commit')
        except: pass
    return None


def download_file(url, local_path):
    """下载文件"""
    print(f"正在下载: {url}")
    temp_path = local_path + '.tmp'
    try:
        with requests.get(url, stream=True, timeout=30) as r:
            r.raise_for_status()
            total = int(r.headers.get('content-length', 0))
            with open(temp_path, 'wb') as f:
                with tqdm(total=total, unit='B', unit_scale=True) as bar:
                    for chunk in r.iter_content(chunk_size=8192):
                        if chunk: f.write(chunk); bar.update(len(chunk))
        os.rename(temp_path, local_path)
        print(f"✓ 下载完成: {local_path}")
        return True
    except Exception as e:
        print(f"✗ 下载失败: {e}")
        if os.path.exists(temp_path): os.remove(temp_path)
        return False


def clean_temp_dir(temp_dir):
    """清理临时目录"""
    if os.path.exists(temp_dir):
        print(f"正在清理旧文件: {temp_dir}")
        try:
            shutil.rmtree(temp_dir)
        except Exception as e:
            print(f"⚠️  清理失败: {e}")
    os.makedirs(temp_dir, exist_ok=True)


def run_winscp_deployment(host, user, password, port, local_files, commit_id):
    """使用 WinSCP 脚本模式执行上传和安装命令"""
    winscp_path = find_winscp()
    if not winscp_path:
        print("\n✗ 错误：未找到 WinSCP.com")
        print("请确保 WinSCP.com 和 WinSCP.exe 在当前目录或已正确打包。")
        return False

    print(f"✓ WinSCP 路径: {winscp_path}")

    # 生成 WinSCP 脚本内容
    script_content = f"""
option batch abort
option confirm off

open sftp://{user}:{password}@{host}:{port}/ -hostkey="*"

# 执行安装命令
call mkdir -p ~/.vscode-server
call tar -xzf ~/vscode_cli_alpine_x64_cli.tar.gz -C ~/.vscode-server
call mkdir -p ~/.vscode-server/bin/{commit_id}
call tar -xzf ~/vscode-server-linux-x64.tar.gz -C ~/.vscode-server/bin/{commit_id} --strip-components=1
call rm ~/vscode-server-linux-x64.tar.gz ~/vscode_cli_alpine_x64_cli.tar.gz

close
exit
"""

    script_file_path = os.path.abspath("winscp_script.txt")
    
    try:
        with open(script_file_path, 'w', encoding='utf-8') as f:
            f.write(script_content)

        print("\n" + "="*60)
        print("开始使用 WinSCP 上传和安装")
        print("="*60)

        log_file_path = os.path.abspath("winscp_log.txt")
        cmd = [
            winscp_path,
            "/console",
            f"/script={script_file_path}",
            f"/log={log_file_path}"
        ]

        # 构建上传命令
        insert_pos = script_content.find("# 执行安装命令")
        put_commands = ""
        for local_file in local_files:
            filename = os.path.basename(local_file)
            # 【修复】使用 os.path.abspath 获取绝对路径
            # 这样无论 WinSCP 的运行目录在哪里，都能找到下载好的文件
            absolute_path = os.path.abspath(local_file)
            put_commands += f'put "{absolute_path}" "{filename}"\n'
        
        final_script = script_content.replace("# 执行安装命令", put_commands + "\n# 执行安装命令")

        
        with open(script_file_path, 'w', encoding='utf-8') as f:
            f.write(final_script)

        # 确定工作目录 (解决打包后找不到 WinSCP.exe 的问题)
        working_dir = os.getcwd()
        if getattr(sys, 'frozen', False):
            working_dir = sys._MEIPASS

        print(f"正在运行 WinSCP 脚本...")
        process = subprocess.Popen(
            cmd, 
            stdout=subprocess.PIPE, 
            stderr=subprocess.STDOUT, 
            encoding='utf-8', 
            errors='replace',
            cwd=working_dir
        )
        
        for line in process.stdout:
            print(line.strip())
            
        process.wait()

        if process.returncode == 0:
            print("\n✓ WinSCP 执行成功，文件已上传并安装。")
            return True
        else:
            print(f"\n✗ WinSCP 执行失败 (返回码: {process.returncode})")
            print(f"请查看日志文件: {log_file_path}")
            return False

    finally:
        if os.path.exists(script_file_path):
            os.remove(script_file_path)


def main():
    print("========================================")
    print("  VSCode Server 离线部署工具")
    print("========================================\n")

    # 1. 交互式输入
    try:
        host = input("请输入服务器 IP 地址: ").strip()
        if not host: raise ValueError("服务器地址不能为空")

        user = input("请输入用户名: ").strip()
        if not user: raise ValueError("用户名不能为空")

        password = getpass.getpass("请输入密码: ").strip()
        if not password: raise ValueError("密码不能为空")

        temp_dir_input = input("请输入临时下载目录 (默认 ./vscode_server_temp): ").strip()
        temp_dir = temp_dir_input if temp_dir_input else "./vscode_server_temp"

        commit_id_input = input("请输入 Commit ID (留空则自动检测): ").strip()
        commit_id = commit_id_input if commit_id_input else None

    except ValueError as e:
        print(f"错误: {e}")
        input("按回车键退出...")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n用户中断操作")
        input("按回车键退出...")
        sys.exit(1)

    # 2. 准备工作
    print(f"\n工作目录: {os.path.abspath(temp_dir)}")
    clean_temp_dir(temp_dir)

    # 3. 获取版本
    if not commit_id:
        commit_id = get_vscode_commit_id()
    
    if not commit_id:
        print("错误: 无法获取 Commit ID，请手动指定")
        input("按回车键退出...")
        sys.exit(1)
    
    print(f"目标 Commit ID: {commit_id}\n")

    # 4. 下载
    server_file_name = "vscode-server-linux-x64.tar.gz"
    cli_file_name = "vscode_cli_alpine_x64_cli.tar.gz"
    
    local_files = [
        os.path.join(temp_dir, server_file_name),
        os.path.join(temp_dir, cli_file_name)
    ]
    
    base_url = f"https://vscode.download.prss.microsoft.com/dbazure/download/stable/{commit_id}/"
    
    if not download_file(base_url + server_file_name, local_files[0]):
        print("下载失败，请检查网络")
        input("按回车键退出...")
        sys.exit(1)
    if not download_file(base_url + cli_file_name, local_files[1]):
        print("下载失败，请检查网络")
        input("按回车键退出...")
        sys.exit(1)

    # 5. 部署
    success = run_winscp_deployment(host, user, password, 22, local_files, commit_id)
    
    if success:
        print("\n" + "="*60)
        print("✓ 部署完成！")
        print("="*60)
    else:
        print("\n部署失败，请查看上方日志。")

    input("\n按回车键退出...")


if __name__ == '__main__':
    main()
