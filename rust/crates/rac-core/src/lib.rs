//! Core library of the Rust predictive-failure-forecasting platform.
pub mod model;
pub mod pipeline;

pub use model::Ensemble;
pub use pipeline::{Alert, AssetState, Export, IngestError, Message, Pipeline, Prediction, Scratch};
