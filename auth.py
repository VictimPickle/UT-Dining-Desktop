import hashlib
from urllib.parse import urlsplit, urlencode
import httpx
from bs4 import BeautifulSoup
from config import BASE, SSO, TIMEOUT
from models import PortalError, AccountChoice, TemporaryError, StopJob

SERVICE = 'UT Dining Desktop'

def vault():
    import keyring
    backend = keyring.get_keyring()
    # Refuse fallback plaintext or null backends.
    if backend.__class__.__module__ not in ('keyring.backends.Windows','keyring.backends.macOS','keyring.backends.SecretService','keyring.backends.kwallet','keyring.backends.libsecret'):
        raise PortalError('No supported OS credential vault. Configure a native keyring backend.')
    return keyring

def save_credentials(username, password):
    if not username or not password: raise PortalError('Enter both username and password.')
    k = vault(); k.set_password(SERVICE, 'password', password); k.set_password(SERVICE, 'username', username)

def credentials():
    k = vault(); u = k.get_password(SERVICE,'username'); p = k.get_password(SERVICE,'password')
    if not u or not p: raise PortalError('Save credentials first.')
    return u,p

def credential_scope():
    username = vault().get_password(SERVICE, 'username')
    if not username: raise PortalError('Save credentials first.')
    return hashlib.sha256(username.strip().casefold().encode()).hexdigest()

def forget_credentials():
    k=vault()
    for key in ('username','password'):
        if k.get_password(SERVICE,key) is not None: k.delete_password(SERVICE,key)

def soup(html): return BeautifulSoup(html,'html.parser')

def form_value(s, name):
    n=s.select_one(f'input[name="{name}"]')
    if n is None or 'value' not in n.attrs: raise PortalError('Expected authentication field missing: '+name)
    return n['value']

def guard(request):
    u=request.url
    if u.scheme!='https' or u.host not in ('dining2.ut.ac.ir','sso1.ut.ac.ir') or u.port not in (443,None):
        raise PortalError('Unexpected authentication redirect; stopped for safety.')

def new_http():
    return httpx.Client(timeout=httpx.Timeout(TIMEOUT),follow_redirects=True,max_redirects=15,
                        event_hooks={'request':[guard]},headers={'User-Agent':'Mozilla/5.0 UT-Dining-Desktop/0.3'},trust_env=True)

def checked(r):
    if r.status_code == 429: raise StopJob('Server rate limit (429); stopped.')
    if r.status_code >= 500: raise TemporaryError(f'Authentication server HTTP {r.status_code}.')
    if r.status_code != 200: raise PortalError(f'Authentication returned HTTP {r.status_code}.')
    return soup(r.text)

class Auth:
    def __init__(self,http=None):
        self.http=http or new_http(); self.account_hash=None; self.pending=None
    def reset(self):
        self.http.cookies.clear(); self.account_hash=None; self.pending=None
    def reauthenticate(self):
        # Expired cookies can make begin() mistake a stale landing page for a session.
        # Keep the account fingerprint; reset() would lose the selected account.
        self.http.cookies.clear()
        self.pending = None
        expected = self.account_hash
        self._selection_confirmed = False
        self.begin()
        if expected is not None and (not self._selection_confirmed or self.account_hash != expected):
            raise PortalError('Previously selected dining account could not be confirmed; sign in manually.')

    def begin(self):
        self.pending=None
        r=self.http.get(BASE+'/'); s=checked(r)
        if r.url.host=='dining2.ut.ac.ir' and (s.select_one('#PersonGroup') or r.url.path.lower().startswith('/userhome')): return
        if r.url.host!='sso1.ut.ac.ir' or r.url.path.lower()!='/apicontainer.sso.rcl1/account/login':
            raise PortalError('Unexpected login page.')
        if not s.select_one('input[name=Password]'): raise PortalError('Login form missing.')
        u,p=credentials()
        data=[('ReturnUrl',form_value(s,'ReturnUrl')),('captcha',''),('Username',u),('Password',p),('RememberLogin','true'),('button','login'),('__RequestVerificationToken',form_value(s,'__RequestVerificationToken')),('RememberLogin','false')]
        r=self.http.post(SSO+'/ApiContainer.SSO.RCL1/Account/login',content=urlencode(data),headers={'Content-Type':'application/x-www-form-urlencoded','Origin':SSO,'Referer':str(r.url)})
        s=checked(r)
        if r.url.host!='dining2.ut.ac.ir': raise PortalError('Login rejected or additional verification required. Check credentials in the official portal.')
        if s.select_one('#PersonGroup') or r.url.path.lower().startswith('/userhome'): return
        if r.url.path.lower()!='/account/oauth2login': raise PortalError('Unexpected dining login continuation.')
        form=s.select_one('form[action="/Account/OAuth2UserSelectReturn"]')
        if form is None: raise PortalError('Dining account selection form missing.')
        options=[]
        for n in form.select('input[name=selectedUser]'):
            label=n.parent.select_one('label')
            if label is None or not n.get('value'): raise PortalError('Unknown account selection format.')
            options.append((label.get_text(' ',strip=True),n['value']))
        if not options: raise PortalError('No dining account available.')
        self.pending=(form_value(form,'__RequestVerificationToken'),form_value(form,'oAuth2ReturnedCode'),options)
        if self.account_hash:
            matches=[i for i,(label,_) in enumerate(options) if self.fingerprint(label)==self.account_hash]
            if len(matches)==1: return self.choose(matches[0])
            raise PortalError('Previously selected dining account no longer uniquely identifiable. Sign in again manually.')
        raise AccountChoice([label for label,_ in options])
    @staticmethod
    def fingerprint(label): return hashlib.sha256(label.encode()).hexdigest()
    def choose(self,index):
        if self.pending is None: raise PortalError('No pending account selection.')
        csrf,code,options=self.pending; label,value=options[index]; self.pending=None
        r=self.http.post(BASE+'/Account/OAuth2UserSelectReturn',data={'__RequestVerificationToken':csrf,'oAuth2ReturnedCode':code,'selectedUser':value},headers={'Origin':BASE,'Referer':BASE+'/Account/OAuth2Login'})
        checked(r)
        if r.url.host!='dining2.ut.ac.ir' or not r.url.path.lower().startswith(('/userhome','/reserves')):
            raise PortalError('Dining account selection not confirmed.')
        self.account_hash=self.fingerprint(label)
        self._selection_confirmed = True
