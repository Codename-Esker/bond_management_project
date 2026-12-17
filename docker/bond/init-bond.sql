-- 개발 환경에서 Django가 독립 테스트 DB를 만들 수 있도록 CREATEDB를 부여합니다.
\getenv app_password BOND_PG_PASSWORD
CREATE ROLE bond_app LOGIN CREATEDB PASSWORD :'app_password';
GRANT CONNECT ON DATABASE bond TO bond_app;
GRANT USAGE, CREATE ON SCHEMA public TO bond_app;
