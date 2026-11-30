"""首次部署时创建本机管理员凭据，不覆盖已有配置，不输出密钥。"""
import json
import os
from pathlib import Path
import secrets

if __name__ == '__main__':
    path = Path(__file__).with_name('admin.local.json')
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
        json.dump({'initial_password': secrets.token_urlsafe(18), 'jwt_secret': secrets.token_urlsafe(48)}, file)
    print('已创建 config/admin.local.json。请在本机查看初始密码，不要提交该文件。')
