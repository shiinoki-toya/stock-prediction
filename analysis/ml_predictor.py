"""ML-based stock predictor using LightGBM.

Walk-forward validation with TimeSeriesSplit to prevent lookahead bias.
"""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')

import pickle
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple

import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.model_selection import TimeSeriesSplit
from loguru import logger

from analysis.feature_engineer import FeatureEngineer


class MLPredictor:
    """LightGBM-based stock return predictor.

    Uses walk-forward validation:
        - Train on past data, predict on future data
        - Re-train periodically as new data becomes available
        - TimeSeriesSplit ensures no data leakage
    """

    DEFAULT_PARAMS = {
        'objective': 'regression',
        'metric': 'mae',
        'boosting_type': 'gbdt',
        'num_leaves': 31,
        'learning_rate': 0.05,
        'feature_fraction': 0.8,
        'bagging_fraction': 0.8,
        'bagging_freq': 5,
        'verbose': -1,
        'n_jobs': 1,
        'seed': 42,
    }

    def __init__(self, params: Optional[Dict[str, Any]] = None, model_dir: str = '/app/data/models'):
        self.params = {**self.DEFAULT_PARAMS}
        if params:
            self.params.update(params)
        self.model_dir = Path(model_dir)
        self.model: Optional[lgb.Booster] = None
        self.feature_names: List[str] = FeatureEngineer.ALL_FEATURES
        self.feature_engineer = FeatureEngineer()

    def train(
        self,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: Optional[pd.DataFrame] = None,
        y_val: Optional[pd.Series] = None,
        num_boost_round: int = 300,
    ) -> Dict[str, Any]:
        """Train a LightGBM model.

        Args:
            X_train: Training features.
            y_train: Training target (forward return %).
            X_val: Validation features (optional).
            y_val: Validation target (optional).
            num_boost_round: Max boosting rounds.

        Returns:
            Dict with training metrics.
        """
        train_data = lgb.Dataset(X_train, label=y_train)

        callbacks = [lgb.log_evaluation(period=0)]  # suppress per-round output
        valid_sets = [train_data]
        valid_names = ['train']

        if X_val is not None and y_val is not None:
            val_data = lgb.Dataset(X_val, label=y_val, reference=train_data)
            valid_sets.append(val_data)
            valid_names.append('valid')
            callbacks.append(lgb.early_stopping(stopping_rounds=30, verbose=False))

        self.model = lgb.train(
            self.params,
            train_data,
            num_boost_round=num_boost_round,
            valid_sets=valid_sets,
            valid_names=valid_names,
            callbacks=callbacks,
        )

        metrics = {
            'best_iteration': self.model.best_iteration if self.model.best_iteration > 0 else num_boost_round,
            'train_samples': len(X_train),
        }

        if X_val is not None:
            metrics['val_samples'] = len(X_val)

        return metrics

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        """Predict forward returns.

        Args:
            X: Feature DataFrame.

        Returns:
            Array of predicted returns (%).
        """
        if self.model is None:
            raise RuntimeError("Model not trained. Call train() first.")
        return self.model.predict(X)

    def get_feature_importance(self, importance_type: str = 'gain') -> pd.DataFrame:
        """Get feature importance.

        Returns:
            DataFrame with feature names and importance values, sorted descending.
        """
        if self.model is None:
            raise RuntimeError("Model not trained.")

        importance = self.model.feature_importance(importance_type=importance_type)
        names = self.model.feature_name()

        df = pd.DataFrame({
            'feature': names,
            'importance': importance,
        }).sort_values('importance', ascending=False).reset_index(drop=True)

        df['importance_pct'] = df['importance'] / df['importance'].sum() * 100
        return df

    def cross_validate(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        n_splits: int = 4,
        num_boost_round: int = 300,
    ) -> Dict[str, Any]:
        """Run TimeSeriesSplit cross-validation.

        Args:
            X: Feature DataFrame (must be time-sorted).
            y: Target Series.
            n_splits: Number of CV splits.
            num_boost_round: Max boosting rounds per fold.

        Returns:
            Dict with per-fold and aggregate metrics.
        """
        tscv = TimeSeriesSplit(n_splits=n_splits)
        fold_results = []

        for fold, (train_idx, val_idx) in enumerate(tscv.split(X)):
            X_train, X_val = X.iloc[train_idx], X.iloc[val_idx]
            y_train, y_val = y.iloc[train_idx], y.iloc[val_idx]

            metrics = self.train(X_train, y_train, X_val, y_val, num_boost_round)

            preds = self.predict(X_val)

            # Calculate metrics
            mae = np.mean(np.abs(preds - y_val.values))
            mse = np.mean((preds - y_val.values) ** 2)
            rmse = np.sqrt(mse)

            # Directional accuracy (does the model predict the correct direction?)
            actual_direction = (y_val.values > 0).astype(int)
            pred_direction = (preds > 0).astype(int)
            direction_accuracy = np.mean(actual_direction == pred_direction) * 100

            # Correlation
            corr = np.corrcoef(preds, y_val.values)[0, 1] if len(preds) > 1 else 0.0

            # Top-N accuracy: Do top-predicted stocks actually outperform?
            n_top = max(5, len(preds) // 10)
            top_idx = np.argsort(preds)[-n_top:]
            bottom_idx = np.argsort(preds)[:n_top]
            top_actual_mean = y_val.values[top_idx].mean()
            bottom_actual_mean = y_val.values[bottom_idx].mean()
            spread = top_actual_mean - bottom_actual_mean

            fold_result = {
                'fold': fold + 1,
                'train_size': len(X_train),
                'val_size': len(X_val),
                'mae': mae,
                'rmse': rmse,
                'direction_accuracy': direction_accuracy,
                'correlation': corr,
                'top_n_return': top_actual_mean,
                'bottom_n_return': bottom_actual_mean,
                'spread': spread,
                'best_iteration': metrics['best_iteration'],
            }
            fold_results.append(fold_result)

            logger.info(f"  Fold {fold+1}: MAE={mae:.3f}%, Dir={direction_accuracy:.1f}%, "
                        f"Corr={corr:.3f}, Spread={spread:+.2f}%")

        # Aggregate
        avg_mae = np.mean([r['mae'] for r in fold_results])
        avg_dir = np.mean([r['direction_accuracy'] for r in fold_results])
        avg_corr = np.mean([r['correlation'] for r in fold_results])
        avg_spread = np.mean([r['spread'] for r in fold_results])

        return {
            'folds': fold_results,
            'avg_mae': avg_mae,
            'avg_direction_accuracy': avg_dir,
            'avg_correlation': avg_corr,
            'avg_spread': avg_spread,
            'n_splits': n_splits,
        }

    def save_model(self, filename: str = 'lgbm_model.txt') -> str:
        """Save model to file."""
        if self.model is None:
            raise RuntimeError("Model not trained.")
        self.model_dir.mkdir(parents=True, exist_ok=True)
        path = self.model_dir / filename
        self.model.save_model(str(path))
        logger.info(f"Model saved to {path}")
        return str(path)

    def load_model(self, filename: str = 'lgbm_model.txt') -> None:
        """Load model from file."""
        path = self.model_dir / filename
        self.model = lgb.Booster(model_file=str(path))
        logger.info(f"Model loaded from {path}")
