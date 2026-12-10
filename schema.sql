-- Rakt Setu — Community Blood Donor Registry and Emergency Request System
-- MySQL 8.0+  |  Team COSMOS
--
-- Run with:  mysql -u root -p < schema.sql
-- The seed script (python seed.py) adds demo data.

CREATE DATABASE IF NOT EXISTS rakt_setu
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE rakt_setu;

-- ---------------------------------------------------------------------------
-- People
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
  id              INT UNSIGNED NOT NULL AUTO_INCREMENT,
  name            VARCHAR(120) NOT NULL,
  email           VARCHAR(190) NOT NULL,
  password_hash   VARCHAR(255) NOT NULL,
  phone           VARCHAR(20) NOT NULL,
  role            ENUM('donor','requester','admin') NOT NULL DEFAULT 'requester',
  is_active       TINYINT(1) NOT NULL DEFAULT 1,
  last_login_at   DATETIME NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_email (email),
  KEY idx_users_role (role),
  KEY idx_users_active (is_active)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS donors (
  id                INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id           INT UNSIGNED NOT NULL,
  blood_group       ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-') NOT NULL,
  date_of_birth     DATE NULL,
  weight_kg         DECIMAL(5,1) NULL,
  city              VARCHAR(80) NOT NULL,
  area              VARCHAR(120) NULL,
  latitude          DECIMAL(9,6) NULL,
  longitude         DECIMAL(9,6) NULL,
  phone             VARCHAR(20) NOT NULL,
  availability      TINYINT(1) NOT NULL DEFAULT 1,
  last_donation_date DATE NULL,
  total_donations   INT UNSIGNED NOT NULL DEFAULT 0,
  verified          TINYINT(1) NOT NULL DEFAULT 0,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_donors_user (user_id),
  KEY idx_donors_blood_group (blood_group),
  KEY idx_donors_city (city),
  KEY idx_donors_availability (availability),
  KEY idx_donors_verified (verified),
  KEY idx_donors_search (blood_group, city, availability, verified),
  CONSTRAINT fk_donors_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------------
-- Requests
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS blood_requests (
  id              INT UNSIGNED NOT NULL AUTO_INCREMENT,
  requester_id    INT UNSIGNED NOT NULL,
  patient_name    VARCHAR(120) NOT NULL,
  patient_age     TINYINT UNSIGNED NULL,
  blood_group     ENUM('A+','A-','B+','B-','AB+','AB-','O+','O-') NOT NULL,
  units           TINYINT UNSIGNED NOT NULL DEFAULT 1,
  hospital_name   VARCHAR(160) NOT NULL,
  city            VARCHAR(80) NOT NULL,
  area            VARCHAR(120) NULL,
  latitude        DECIMAL(9,6) NULL,
  longitude       DECIMAL(9,6) NULL,
  location_source ENUM('hospital','city','manual') NOT NULL DEFAULT 'city',
  urgency         ENUM('critical','urgent','planned') NOT NULL DEFAULT 'urgent',
  status          ENUM('pending','verified','matching','fulfilled','cancelled','rejected')
                  NOT NULL DEFAULT 'pending',
  contact_phone   VARCHAR(20) NOT NULL,
  notes           TEXT NULL,
  needed_by       DATETIME NULL,
  verified_at     DATETIME NULL,
  fulfilled_at    DATETIME NULL,
  verified_by     INT UNSIGNED NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_requests_blood_group (blood_group),
  KEY idx_requests_city (city),
  KEY idx_requests_status (status),
  KEY idx_requests_urgency (urgency),
  KEY idx_requests_created (created_at),
  KEY idx_requests_queue (status, urgency, created_at),
  CONSTRAINT fk_requests_requester FOREIGN KEY (requester_id) REFERENCES users (id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_requests_verifier FOREIGN KEY (verified_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_requests_units CHECK (units BETWEEN 1 AND 10)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS request_matches (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  request_id  INT UNSIGNED NOT NULL,
  donor_id    INT UNSIGNED NOT NULL,
  status      ENUM('notified','accepted','declined','donated') NOT NULL DEFAULT 'notified',
  score       DECIMAL(5,1) NOT NULL DEFAULT 0,
  distance_km DECIMAL(6,1) NULL,
  notified_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  responded_at DATETIME NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_match_request_donor (request_id, donor_id),
  KEY idx_matches_request (request_id, status),
  KEY idx_matches_donor (donor_id, status),
  KEY idx_matches_notified (notified_at),
  CONSTRAINT fk_matches_request FOREIGN KEY (request_id) REFERENCES blood_requests (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_matches_donor FOREIGN KEY (donor_id) REFERENCES donors (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS notifications (
  id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     INT UNSIGNED NOT NULL,
  request_id  INT UNSIGNED NULL,
  channel     ENUM('inapp','email','sms') NOT NULL DEFAULT 'inapp',
  subject     VARCHAR(180) NOT NULL,
  body        TEXT NOT NULL,
  status      ENUM('queued','sent','read','failed') NOT NULL DEFAULT 'sent',
  sent_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  read_at     DATETIME NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_notifications_user (user_id, status, created_at),
  KEY idx_notifications_request (request_id),
  CONSTRAINT fk_notifications_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_notifications_request FOREIGN KEY (request_id) REFERENCES blood_requests (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS donation_history (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT,
  donor_id      INT UNSIGNED NOT NULL,
  request_id    INT UNSIGNED NULL,
  donated_on    DATE NOT NULL,
  hospital_name VARCHAR(160) NOT NULL,
  city          VARCHAR(80) NOT NULL,
  units         TINYINT UNSIGNED NOT NULL DEFAULT 1,
  notes         VARCHAR(255) NULL,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_donations_donor (donor_id, donated_on),
  KEY idx_donations_request (request_id),
  CONSTRAINT fk_donations_donor FOREIGN KEY (donor_id) REFERENCES donors (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_donations_request FOREIGN KEY (request_id) REFERENCES blood_requests (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS audit_log (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  actor_id    INT UNSIGNED NULL,
  action      VARCHAR(80) NOT NULL,
  entity_type VARCHAR(40) NULL,
  entity_id   INT UNSIGNED NULL,
  details     TEXT NULL,
  ip_address  VARCHAR(45) NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_audit_actor (actor_id),
  KEY idx_audit_created (created_at),
  KEY idx_audit_entity (entity_type, entity_id),
  CONSTRAINT fk_audit_actor FOREIGN KEY (actor_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

-- Lightweight, database-backed login throttling (survives restarts).
CREATE TABLE IF NOT EXISTS login_attempts (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  email       VARCHAR(190) NOT NULL,
  ip_address  VARCHAR(45) NOT NULL,
  success     TINYINT(1) NOT NULL DEFAULT 0,
  attempted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_login_email (email, attempted_at),
  KEY idx_login_ip (ip_address, attempted_at)
) ENGINE=InnoDB;
