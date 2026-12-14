-- Geodatabase de PRUEBA que imita ArcGIS sobre Oracle 11gR2 con ST_GEOMETRY (Esri). Datos ficticios.
-- Se usa con el contenedor gvenzl/oracle-xe:11-slim (infra/pruebas/sig_oracle11g.py). No es el SIG real:
-- el tipo SDE.ST_GEOMETRY tiene los mismos atributos que el de Esri, y sde.st_astext se comporta como cuando el
-- extproc está configurado (sde.prueba_extproc = 1) o como cuando falta (0, error ORA-28575).
WHENEVER SQLERROR CONTINUE
DROP USER lector_sig CASCADE;
DROP USER sig CASCADE;
DROP USER sde CASCADE;
WHENEVER SQLERROR EXIT FAILURE

CREATE USER sde IDENTIFIED BY "sde-pruebas" DEFAULT TABLESPACE users QUOTA UNLIMITED ON users;
GRANT CREATE SESSION, CREATE TYPE, CREATE PROCEDURE, CREATE TABLE TO sde;
CREATE USER sig IDENTIFIED BY "sig-pruebas" DEFAULT TABLESPACE users QUOTA UNLIMITED ON users;
GRANT CREATE SESSION, CREATE TABLE, CREATE VIEW TO sig;
-- Usuario exclusivo de solo lectura (sección 5): solo CREATE SESSION y SELECT sobre las vistas
CREATE USER lector_sig IDENTIFIED BY "lector-pruebas";
GRANT CREATE SESSION TO lector_sig;

CREATE OR REPLACE TYPE sde.st_geometry AS OBJECT (
  entity NUMBER(38), numpts NUMBER(38), minx FLOAT(64), miny FLOAT(64), maxx FLOAT(64), maxy FLOAT(64),
  minz FLOAT(64), maxz FLOAT(64), minm FLOAT(64), maxm FLOAT(64), area FLOAT(64), len FLOAT(64),
  srid NUMBER(38), points BLOB
) NOT FINAL;
/
GRANT EXECUTE ON sde.st_geometry TO sig WITH GRANT OPTION;
GRANT EXECUTE ON sde.st_geometry TO lector_sig;

CREATE TABLE sde.prueba_config (extproc NUMBER(1));
INSERT INTO sde.prueba_config VALUES (1);
COMMIT;

CREATE OR REPLACE FUNCTION sde.st_point(x NUMBER, y NUMBER, srid NUMBER) RETURN sde.st_geometry IS
BEGIN
  RETURN sde.st_geometry(1, 1, x, y, x, y, NULL, NULL, NULL, NULL, 0, 0, srid, NULL);
END;
/
CREATE OR REPLACE FUNCTION sde.st_astext(g sde.st_geometry) RETURN CLOB IS
  v NUMBER;
BEGIN
  SELECT extproc INTO v FROM sde.prueba_config;
  IF v = 0 THEN
    RAISE_APPLICATION_ERROR(-20000, 'ORA-28575: unable to open RPC connection to external procedure agent');
  END IF;
  IF g IS NULL THEN RETURN NULL; END IF;
  RETURN TO_CLOB('POINT  (' || TO_CHAR(g.minx, 'FM9999999990.00000000', 'NLS_NUMERIC_CHARACTERS=''.,''') || ' '
                 || TO_CHAR(g.miny, 'FM9999999990.00000000', 'NLS_NUMERIC_CHARACTERS=''.,''') || ')');
END;
/
GRANT EXECUTE ON sde.st_point TO sig;
GRANT EXECUTE ON sde.st_astext TO lector_sig;
GRANT EXECUTE ON sde.st_point TO lector_sig;
GRANT SELECT ON sde.prueba_config TO lector_sig;

-- Clases de entidad (tablas base) y vistas versionadas *_EVW como en ArcGIS
CREATE TABLE sig.subestacion (objectid NUMBER PRIMARY KEY, codigo VARCHAR2(20), nombre VARCHAR2(80),
  zona VARCHAR2(10), shape sde.st_geometry);
CREATE TABLE sig.alimentador (objectid NUMBER PRIMARY KEY, codigo VARCHAR2(20), nombre VARCHAR2(80),
  cod_subestacion VARCHAR2(20), tension_kv NUMBER(6,2));
CREATE TABLE sig.poste (objectid NUMBER PRIMARY KEY, globalid VARCHAR2(38), codigo_poste VARCHAR2(30),
  cod_alimentador VARCHAR2(20), direccion VARCHAR2(200), sector VARCHAR2(80), ciudad VARCHAR2(80),
  last_edited_date DATE, shape sde.st_geometry);
CREATE TABLE sig.estructura (objectid NUMBER PRIMARY KEY, globalid VARCHAR2(38), poste_globalid VARCHAR2(38),
  cod_estructura VARCHAR2(20), last_edited_date DATE);
CREATE TABLE sig.transformador (objectid NUMBER PRIMARY KEY, codigo VARCHAR2(20), num_serie VARCHAR2(40),
  kva NUMBER(8,2), fases NUMBER(1), poste_globalid VARCHAR2(38), cod_alimentador VARCHAR2(20),
  cod_estructura VARCHAR2(20), estado VARCHAR2(20), marca VARCHAR2(60), anio NUMBER(4), tipo VARCHAR2(20),
  last_edited_date DATE, shape sde.st_geometry);
CREATE TABLE sig.cliente (objectid NUMBER PRIMARY KEY, codigo_unico VARCHAR2(20), nombre VARCHAR2(120),
  tarifa VARCHAR2(10), cod_transformador VARCHAR2(20), direccion VARCHAR2(200), sector VARCHAR2(80),
  ciudad VARCHAR2(80), cedula VARCHAR2(13), telefono VARCHAR2(15), last_edited_date DATE, shape sde.st_geometry);

CREATE VIEW sig.subestacion_evw AS SELECT * FROM sig.subestacion;
CREATE VIEW sig.alimentador_evw AS SELECT * FROM sig.alimentador;
CREATE VIEW sig.poste_evw AS SELECT * FROM sig.poste;
CREATE VIEW sig.estructura_evw AS SELECT * FROM sig.estructura;
CREATE VIEW sig.transformador_evw AS SELECT * FROM sig.transformador;
CREATE VIEW sig.cliente_evw AS SELECT * FROM sig.cliente;
GRANT SELECT ON sig.subestacion_evw TO lector_sig;
GRANT SELECT ON sig.alimentador_evw TO lector_sig;
GRANT SELECT ON sig.poste_evw TO lector_sig;
GRANT SELECT ON sig.estructura_evw TO lector_sig;
GRANT SELECT ON sig.transformador_evw TO lector_sig;
GRANT SELECT ON sig.cliente_evw TO lector_sig;

-- Datos ficticios (coordenadas UTM 17S cerca de Milagro; fechas de edición en UTC como el editor tracking)
INSERT INTO sig.subestacion VALUES (1, 'SE-MN', 'Milagro Norte (prueba)', 'MIL-U', sde.st_point(653400, 9763900, 32717));
INSERT INTO sig.alimentador VALUES (1, 'AL-MN-01', 'Milagro Norte 1 (prueba)', 'SE-MN', 13.8);
BEGIN
  FOR i IN 1..250 LOOP
    INSERT INTO sig.poste VALUES (i, '{P' || LPAD(i, 6, '0') || '}', 'PMIL' || LPAD(i, 5, '0'), 'AL-MN-01',
      'Calle ficticia ' || i, 'Sector ' || MOD(i, 7), 'Milagro', DATE '2026-11-01' + i / 24,
      sde.st_point(653000 + i * 3.5, 9763000 + i * 2.25, 32717));
    INSERT INTO sig.estructura VALUES (i, '{E' || LPAD(i, 6, '0') || '}', '{P' || LPAD(i, 6, '0') || '}', 'EST-1F',
      DATE '2026-11-01' + i / 24);
    IF MOD(i, 5) = 0 THEN
      INSERT INTO sig.transformador VALUES (i, 'T-P' || i, 'SER-PRUEBA-' || i, 25 + MOD(i, 3) * 12.5, 1,
        '{P' || LPAD(i, 6, '0') || '}', 'AL-MN-01', 'EST-1F', 'INSTALADO', 'Marca Ficticia', 2015, 'CONVENCIONAL',
        DATE '2026-11-01' + i / 24, sde.st_point(653000 + i * 3.5, 9763000 + i * 2.25, 32717));
    END IF;
    INSERT INTO sig.cliente VALUES (i, 'CU' || LPAD(i, 8, '0'), 'Cliente Ficticio ' || i,
      CASE MOD(i, 4) WHEN 0 THEN 'C' ELSE 'R' END, 'T-P' || (i - MOD(i, 5) + 5), 'Calle ficticia ' || i,
      'Sector ' || MOD(i, 7), 'Milagro', '09' || LPAD(i, 8, '0'), '099' || LPAD(i, 7, '0'),
      DATE '2026-11-01' + i / 24, sde.st_point(653001 + i * 3.5, 9763001 + i * 2.25, 32717));
  END LOOP;
  COMMIT;
END;
/
EXIT
