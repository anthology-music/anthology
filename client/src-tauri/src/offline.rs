//! Offline content in the native part (change offline-sync, design.md, decisions 5 to 7). The
//! web client gets no permission to reach the disk: it names keys, the native part owns the files.

pub mod file_service;
