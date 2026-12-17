import fitz


def build_plant_disease_pdf_fixtures():
    """Generate 3 synthetic multi-page plant leaf disease PDFs for testing."""
    specs = [
        (
            "01_classical_ml_plant_leaf.pdf",
            "Classical Machine Learning Approaches for Plant Leaf Disease Detection (Synthetic Test Paper 1)",
            "Synthetic Author A, Synthetic Author B",
            [
                (
                    "Classical Machine Learning Approaches for Plant Leaf Disease Detection\n"
                    "(Synthetic Test Fixture 1 - Not a Published Citation)\n\n"
                    "Abstract\n"
                    "This synthetic study evaluates classical machine learning algorithms including Support Vector Machines (SVM), "
                    "Random Forest (RF), and k-Nearest Neighbors (k-NN) with handcrafted color histograms and Gray-Level Co-occurrence Matrix (GLCM) "
                    "texture features for tomato and potato leaf disease classification.\n"
                    "Keywords: Classical Machine Learning, SVM, Random Forest, GLCM, Plant Leaf Disease\n\n"
                    "1. Introduction\n"
                    "Early detection of foliar diseases reduces crop yield loss in precision agriculture."
                ),
                (
                    "2. Methodology and Dataset\n"
                    "We segmented leaf lesions using K-means clustering in HSV color space and extracted 22 GLCM texture features. "
                    "Experiments were conducted on a 3,000-image subset of PlantVillage covering early blight, late blight, and healthy leaves. "
                    "SVM with an RBF kernel achieved 88.4% accuracy and 0.87 macro F1-score, while Random Forest achieved 86.1% accuracy.\n\n"
                    "3. Limitations\n"
                    "Classical machine learning relies heavily on manual feature engineering, struggles with complex field backgrounds, "
                    "and degrades under variable outdoor illumination and occlusion.\n"
                    "Future Work: Automated representation learning and domain adaptation to uncontrolled field environments."
                ),
            ],
        ),
        (
            "02_cnn_transfer_learning_plant_leaf.pdf",
            "Deep Convolutional Neural Networks and Transfer Learning for Plant Disease Classification (Synthetic Test Paper 2)",
            "Synthetic Author C, Synthetic Author D",
            [
                (
                    "Deep Convolutional Neural Networks and Transfer Learning for Plant Disease Classification\n"
                    "(Synthetic Test Fixture 2 - Not a Published Citation)\n\n"
                    "Abstract\n"
                    "This synthetic study investigates Convolutional Neural Networks (CNNs) and transfer learning using ResNet50, VGG16, "
                    "and InceptionV3 pre-trained on ImageNet and fine-tuned for multi-crop plant leaf disease classification.\n"
                    "Keywords: CNN, Transfer Learning, ResNet50, VGG16, Plant Pathology\n\n"
                    "1. Introduction\n"
                    "Transfer learning eliminates manual feature engineering by reusing hierarchical visual filters."
                ),
                (
                    "2. Experimental Setup and Results\n"
                    "Using 54,305 images across 38 classes from PlantVillage with data augmentation (random rotation and flipping), "
                    "fine-tuned ResNet50 achieved 97.6% test accuracy and 0.97 F1-score, outperforming VGG16 (95.2%) and InceptionV3 (96.4%).\n\n"
                    "3. Limitations and Challenges\n"
                    "Deep CNN models like ResNet50 and VGG16 require high GPU memory and millions of parameters, hindering smartphone deployment. "
                    "Models also show accuracy drops when tested on real field photographs collected outside controlled laboratory backgrounds."
                ),
            ],
        ),
        (
            "03_lightweight_xai_plant_leaf.pdf",
            "Lightweight and Explainable AI for Edge Plant Leaf Disease Diagnosis (Synthetic Test Paper 3)",
            "Synthetic Author E, Synthetic Author F",
            [
                (
                    "Lightweight and Explainable AI for Edge Plant Leaf Disease Diagnosis\n"
                    "(Synthetic Test Fixture 3 - Not a Published Citation)\n\n"
                    "Abstract\n"
                    "This synthetic study proposes a lightweight MobileNetV3-Small and EfficientNet-Lite architecture paired with "
                    "Explainable AI (XAI) methods—specifically Grad-CAM and SHAP—for real-time mobile plant leaf disease diagnosis.\n"
                    "Keywords: Lightweight CNN, MobileNetV3, Explainable AI, Grad-CAM, Edge Agriculture\n\n"
                    "1. Introduction\n"
                    "Smallholder farmers need offline mobile inference, while agronomists require transparent visual explanations."
                ),
                (
                    "2. Why Explainability Matters and Results\n"
                    "Explainability (XAI) via Grad-CAM heatmaps is critical in plant disease detection because it verifies that the classifier "
                    "attends to actual necrotic leaf lesions rather than spurious soil or lighting artifacts, building clinician and farmer trust. "
                    "MobileNetV3-Small achieved 95.8% accuracy with only 2.5M parameters and 18 ms inference latency on mobile CPUs.\n\n"
                    "3. Limitations and Future Research\n"
                    "Current Grad-CAM visualizations are qualitative and lack quantitative faithfulness benchmarks across multi-infection leaves. "
                    "Future work should explore federated edge learning and calibrated uncertainty estimation."
                ),
            ],
        ),
    ]

    output = []
    for filename, title, author, pages in specs:
        doc = fitz.open()
        for text in pages:
            pg = doc.new_page()
            pg.insert_text((60, 60), text, fontsize=10.5)
        doc.set_metadata({"title": title, "author": author})
        pdf_bytes = doc.tobytes()
        doc.close()
        output.append((filename, title, pdf_bytes))
    return output
